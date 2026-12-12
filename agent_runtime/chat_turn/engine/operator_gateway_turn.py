"""The operator chat's turn, run on the serve's in-process gateway engine (one turn engine).

Row ``RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT``; plan
``docs/agent-runtime-harness/planned/operator-chat-on-the-gateway-engine-2026-11-21.md``. An
Intelligence conversation runs ``tui_gateway``'s ``prompt.submit`` on an in-process session
(``conversations/in_process_peer.py``); a Mission Control chat turn now runs the SAME function on a
gateway session of its own with ``source`` :data:`OPERATOR_SOURCE`, resumed on the chat's tip in the
store that holds the chat (the runner's ``session_db``: the persona's profile store, or the head's).

What the operator lane decides about a turn (``operator_turn_policy.OperatorTurn``: scopes, budgets,
MCP admission, the persona's prompt policy, the tool block, the live-turn registry) is supplied to the
gateway as session policy through fork seams it calls:

* construction — the gateway's ``agent_factory._make_agent`` asks ``worker_app_functions.operator_agent``
  first, which hands an operator session's build to :func:`construct`: the agent the turn's policy builds
  (``OperatorTurn.construct_agent``, the one builder of an operator chat's agent), with the turn door
  installed;
* the turn — ``worker_app_functions.bind`` pins the session's model (:func:`pin_session`), and the door
  wraps the agent's ``run_conversation``: the gateway calls it from its own turn thread and the door runs
  the turn's policy (``OperatorTurn.converse``) around the real call there. The policy's scopes go in the
  door, not in ``bind``: the gateway binds its own profile scope after ``bind``, and the persona's profile
  must be the innermost binding of the turn.

The caller (:func:`run_turn`) acquires the chat's actor (the resident registry still decides when one
is built), submits an empty-text turn to the session (the agent writes the turn's user row, one
transcript), and waits for the door to hand back the turn's ``(raw result, agent, timing)`` or its
exception. A turn the gateway starts by itself on an operator session reaches the door with no pending
operator turn: its goal continuation runs nothing (the gateway judged; the operator settle continues,
:class:`EngineJudgedGoal`), and a completion its notification poller claimed is delivered as an operator
turn of the chat, run inline on this session's agent (:func:`inline_turn`).
"""

from __future__ import annotations

import contextlib
import functools
import logging
import threading
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_runtime.conversations.in_process_peer import InProcessPeer

__layer__ = "lanes"
__all__ = [
    "OPERATOR_SOURCE",
    "construct",
    "engine_judged_goals",
    "has_open_session",
    "inline_turn",
    "is_operator",
    "open_actor",
    "pin_session",
    "release_turn",
    "run_turn",
]

logger = logging.getLogger(__name__)

#: The ``source`` an operator chat's gateway session carries; the seams dispatch on it.
OPERATOR_SOURCE = "eternia_operator"

#: How long a turn may run past its wall budget before the caller stops waiting for the door.
_WAIT_GRACE_SECONDS = 60.0


@dataclass
class _Build:
    execution: Any
    peer: _StorePeer
    agent: Any = None
    #: What the construction raised: the gateway answers a failed build with a bare 5000.
    error: BaseException | None = None


@dataclass
class _Turn:
    execution: Any
    text: str
    done: threading.Event = field(default_factory=threading.Event)
    #: Set when the gateway has finished the turn, its goal judge included (its ``session.info``).
    settled: threading.Event = field(default_factory=threading.Event)
    #: Set when the operator lane has settled the turn (:func:`release_turn`): the gateway's goal judge
    #: waits for it, so a judge always reads a settled turn and the chat lists what is checking.
    released: threading.Event = field(default_factory=threading.Event)
    outcome: tuple | None = None
    error: BaseException | None = None
    agent: Any = None
    home: Path | None = None
    #: The chat's goal as the turn found it: the judge ran on this turn when it moved.
    goal_before: tuple | None = None


_building: ContextVar[_Build | None] = ContextVar("operator_gateway_build", default=None)
#: The agent whose door this thread is inside: the execution's own call into it passes straight through.
_inline: ContextVar[Any] = ContextVar("operator_gateway_inline_agent", default=None)

_lock = threading.Lock()


@dataclass(eq=False)
class _StorePeer:
    """One transport generation. Its callbacks can only consume this generation's turns."""

    home: Path
    opened: Future[InProcessPeer] = field(default_factory=Future)
    pending: dict[str, deque[_Turn]] = field(default_factory=dict)
    settling: dict[str, _Turn] = field(default_factory=dict)
    closed: bool = False

    @property
    def transport(self) -> InProcessPeer:
        return self.opened.result()


_peers: dict[Path, _StorePeer] = {}
#: Operator attachments are owned per store and durable chat, across native tip rotations.
_actors: dict[tuple[Path, str], _SessionActor] = {}
#: The latest turn on each chat root: the goal loop's decision about it is read from here.
_last_turn: dict[str, _Turn] = {}

#: How long a settle waits for the gateway's goal judge (a model call; ~3 minutes held on the QA fixture).
JUDGE_WAIT_SECONDS = 900.0
#: How long the gateway's turn waits for the operator lane to settle the turn before it judges anyway.
RELEASE_WAIT_SECONDS = 120.0
#: Turns waiting for the operator lane's settle, by client message id.
_unreleased: dict[str, _Turn] = {}


def is_operator(session: dict | None) -> bool:
    return (session or {}).get("source") == OPERATOR_SOURCE


# ── the gateway seam ────────────────────────────────────────────────────────


def construct(sid: str) -> Any:
    """Build an operator session's agent (the gateway's ``_make_agent`` asks ``worker_app_functions.
    operator_agent`` first).

    The build is the turn that asked for the session (:func:`open_actor`), so the agent is the one its
    policy builds (``OperatorTurn.construct_agent``), under the persona's scopes.
    """

    build = _building.get()
    if build is None:
        raise RuntimeError("an operator chat session is built only by its own turn")
    from agent_runtime.agents import persona_profile_context

    execution = build.execution
    # The gateway binds its own (launch) scope around a build; the persona's profile is bound again
    # here so the agent is constructed where the runner path constructs it.
    try:
        with persona_profile_context(execution.binding, runtime_root=execution.request.runtime_root):
            agent = execution.construct_agent()
        try:
            refuse_an_unshipped_transport(agent)
        except BaseException:
            with contextlib.suppress(Exception):
                agent.close()  # built, never handed to the gateway: nothing else will close it
            raise
    except BaseException as exc:
        build.error = exc
        raise
    _install_door(agent, sid, build.peer)
    build.agent = agent
    return agent


#: The api_modes whose requests an in-tree transport builds (``agent.transports._TRANSPORT_MODULES``).
_TRANSPORT_BACKED_MODES = frozenset({"anthropic_messages", "codex_responses", "chat_completions", "bedrock_converse"})


def refuse_an_unshipped_transport(agent: Any) -> None:
    """Refuse, typed and before any token, an agent whose api_mode has no transport in this build.

    The registry answers None for a mode whose module did not import (``agent.transports.get_transport``),
    and agent construction accepts the mode unchecked, so the turn died later on ``None.build_kwargs`` and
    was retried three times as an unknown failure (RT-FU-A-PHONE-BUNDLE-SHIPS-EVERY-PROVIDER-TRANSPORT,
    every Claude turn on the owner's phone). The bundle now ships every transport a phone serves; this is
    the guard for a build that does not, read by the console as ``runtime_dependency_missing``.
    MUTATION: return at the top and test_operator_gateway_turn's "an agent whose transport this build
    lacks is refused before a token" reddens.
    """

    mode = str(getattr(agent, "api_mode", "") or "")
    if mode not in _TRANSPORT_BACKED_MODES:
        return
    from agent.transports import get_transport

    if get_transport(mode) is not None:
        return
    from types import SimpleNamespace

    from agent_runtime.providers import ProviderDependencyError

    provider = str(getattr(agent, "provider", "") or "")
    summary = (f"This build of the agent engine cannot send {mode} requests (no transport for it is "
               f"installed), so {provider or 'this provider'}'s models cannot run here. Choose a model from "
               f"another provider, or update Eternia.")
    raise ProviderDependencyError(
        f"Harness provider dependency preflight failed before token spend: no transport for {mode}",
        persona=SimpleNamespace(provider=provider or None, model=getattr(agent, "model", None)),
        issues=[{"kind": "runtime_dependency_missing", "package": f"agent.transports ({mode})", "summary": summary}],
    )


def pin_session(session: dict | None) -> None:
    """Before an operator session's turn (``worker_app_functions.bind``): its agent runs the model the
    operator lane resolved, so the gateway's per-turn config-model sync must leave it where it is, and the
    gateway's first-contact onboarding note stays out of it."""

    if not is_operator(session):
        return
    # The operator lane builds its own turn context (Eternia's onboarding, not the install's first-message
    # note), and that note's latch would write the store home's config.yaml on a fresh store.
    session["first_contact_owned"] = True
    agent = session.get("agent")
    if agent is not None:
        session["model_override"] = {"model": getattr(agent, "model", None),
                                     "provider": getattr(agent, "provider", None)}


def _install_door(agent: Any, sid: str, peer: _StorePeer) -> None:
    original = agent.run_conversation
    agent._operator_gateway_sid = sid

    @functools.wraps(original)
    def run_conversation(*args: Any, **kwargs: Any) -> Any:
        if _inline.get() is agent:  # the execution's own call into the agent
            return original(*args, **kwargs)
        message = args[0] if args else kwargs.get("user_message")
        turn = _take_pending(peer, sid) if isinstance(message, str) and not message.strip() else None
        token = _inline.set(agent)
        try:
            if turn is None:
                return _gateway_turn(agent, sid, args, kwargs)
            try:
                turn.outcome = turn.execution.converse(agent)
            except BaseException as exc:
                turn.error = exc
                _expect_settle(peer, sid, turn)
                turn.done.set()
                raise
            drop_harness_steer(turn.outcome[0], sid)
            _mark_checking(turn)
            _expect_settle(peer, sid, turn)
            turn.done.set()
            if not turn.released.wait(RELEASE_WAIT_SECONDS):
                logger.warning("operator_gateway_release_late sid=%s: judging before the turn settled", sid)
            return turn.outcome[0]
        finally:
            _inline.reset(token)

    agent.run_conversation = run_conversation


@dataclass
class _Inline:
    """A turn the gateway started on an operator chat, run as that chat's operator turn on this thread."""

    agent: Any
    key: str
    outcome: tuple | None = None


_inline_turn: ContextVar[_Inline | None] = ContextVar("operator_gateway_inline_turn", default=None)


def _gateway_turn(agent: Any, sid: str, args: tuple, kwargs: dict) -> Any:
    """A turn the gateway started by itself on an operator chat.

    * Its goal continuation: the chat's goal loop is the gateway's (its judge ran on the turn before),
      and the operator lane turns the decision into its next turn, a queued send with the turn's own
      arguments (``work_store.goal_turns``). This turn runs nothing: an interrupted, empty turn, which
      the gateway neither judges nor records.
    * A completion the gateway's notification poller claimed for the chat (the one completion drain):
      delivered as an operator turn of the chat, through the mission-chat door like any delivery
      (``dispatch_delivery.forge``), and run right here, on this session's agent (:func:`inline_turn`).
    """

    text = args[0] if args else kwargs.get("user_message")
    actor = getattr(agent, "_operator_gateway_actor", None)
    if isinstance(text, str) and is_harness_notice(text):
        # A harness notice is never a message to the chat: it belongs to the turn that raised it.
        logger.warning("operator_gateway_notice_dropped sid=%s: a harness notice is never delivered as a turn", sid)
        return _empty_turn(kwargs)
    if actor is None or not isinstance(text, str) or _is_goal_continuation(actor, agent, text):
        logger.info("operator_gateway_followup sid=%s: continued by the operator lane", sid)
        return _empty_turn(kwargs)
    return _deliver(agent, actor, text, kwargs)


#: What a harness notice's text opens with: the steer line (``profile_runner/mcp_lane.py``,
#: ``turn_budget``) and the envelope a timeline notification rides in (``agent_runtime.upstream_doors.steering``).
_HARNESS_NOTICE_PREFIXES = ("[harness]", "- [harness]", "[Runtime note: background event, not a user instruction]")


def is_harness_notice(text: str) -> bool:
    """Whether ``text`` is a notice the harness steered into a turn, not something anyone sent the chat."""

    return str(text or "").lstrip().startswith(_HARNESS_NOTICE_PREFIXES)


def drop_harness_steer(result: Any, sid: str = "") -> Any:
    """Drop the harness notices left in an operator turn's ``pending_steer``; keep what a person steered.

    A notice the harness steers into a turn (MCP tools unavailable, the wall-budget checkpoint) is
    delivered on the turn's next tool result. A turn that calls no tool never needed it, and the
    finalizer hands it back as ``pending_steer``, which the gateway requeues as the chat's next user
    prompt (``tui_gateway.prompt_turn._run_post_turn_followups``). On an operator chat that prompt is
    then delivered as a new turn, which raises the same notice: on 2026-11-23 the owner's serve ran 85
    turns of it in six minutes (RT-FU-A-TOOL-AVAILABILITY-NOTICE-RE-SENDS-ITSELF-AS-A-NEW-CHAT-TURN-EVERY-
    FEW-SECONDS). The notice ends with the turn that raised it.
    MUTATION: return ``result`` at the top and test_operator_gateway_turn's "a notice left over at a
    turn's end is never requeued as the chat's next prompt" reddens.
    """

    steer = result.get("pending_steer") if isinstance(result, dict) else None
    if not steer:
        return result
    inputs = getattr(steer, "inputs", None)
    if inputs is None:  # a plain string: provenance lost, so read the text
        if is_harness_notice(str(steer)):
            result.pop("pending_steer", None)
            logger.warning("operator_gateway_notice_steer_dropped sid=%s inputs=1", sid)
        return result
    kept = tuple(item for item in inputs if item.kind == "steer" and not is_harness_notice(item.text))
    if len(kept) == len(inputs):
        return result
    if kept:
        from agent_runtime.upstream_doors import PendingSteer

        result["pending_steer"] = PendingSteer(kept)
    else:
        result.pop("pending_steer", None)
    logger.warning("operator_gateway_notice_steer_dropped sid=%s inputs=%d", sid, len(inputs) - len(kept))
    return result


#: The loop breaker on a chat's deliveries: the same text delivered this many times inside the window
#: stops there, and says so in the log.
_REPEAT_LIMIT = 3
_REPEAT_WINDOW_SECONDS = 120.0
_recent_deliveries: dict[tuple[str, str], deque[float]] = {}


def _repeat_refused(root: str, text: str) -> bool:
    """Record a delivery of ``text`` to ``root``; True when it is a repeat past the limit.

    The backstop under :func:`drop_harness_steer`: whatever else re-sends one message to a chat, it can
    not bill a model more than :data:`_REPEAT_LIMIT` times in :data:`_REPEAT_WINDOW_SECONDS`.
    MUTATION: return False at the top and test_operator_gateway_turn's "the same delivery to a chat
    stops at the repeat limit" reddens.
    """

    import hashlib
    import time

    now = time.monotonic()
    key = (root, hashlib.sha256(text.strip().encode("utf-8", "replace")).hexdigest())
    with _lock:
        stamps = _recent_deliveries.setdefault(key, deque())
        while stamps and now - stamps[0] > _REPEAT_WINDOW_SECONDS:
            stamps.popleft()
        if len(stamps) >= _REPEAT_LIMIT:
            return True
        stamps.append(now)
        for stale in [k for k, v in _recent_deliveries.items() if v and now - v[-1] > _REPEAT_WINDOW_SECONDS]:
            _recent_deliveries.pop(stale, None)
    return False


def _empty_turn(kwargs: dict) -> dict:
    history = kwargs.get("conversation_history")
    return {"final_response": "", "interrupted": True, "completed": False,
            "messages": list(history) if isinstance(history, list) else []}


def _is_goal_continuation(actor: Any, agent: Any, text: str) -> bool:
    from hermes_cli.goals import GoalManager

    from agent_runtime.install_roots import process_home_scope

    with process_home_scope(actor.home):
        prompt = GoalManager(str(getattr(agent, "session_id", "") or actor.key)).next_continuation_prompt()
    return bool(prompt) and prompt.strip() == text.strip()


def _deliver(agent: Any, actor: Any, text: str, kwargs: dict) -> Any:
    import uuid

    from agent_runtime.dispatch_delivery.forge import _sender_persona, forge_delivery_turn

    owner = _sender_persona(actor.root) if actor.root else None
    if owner is None:
        logger.warning("operator_gateway_notice_unowned root=%s: no persona instance owns the chat", actor.root)
        return _empty_turn(kwargs)
    if _repeat_refused(actor.root, text):
        logger.warning("operator_gateway_notice_loop_broken root=%s chars=%d: the same delivery reached the chat "
                       "%d times in %.0fs; not run again", actor.root, len(text), _REPEAT_LIMIT, _REPEAT_WINDOW_SECONDS)
        return _empty_turn(kwargs)
    inline = _Inline(agent, actor.key)
    token = _inline_turn.set(inline)
    try:
        ok, _payload = forge_delivery_turn(root_session_id=actor.root, persona_id=owner[0],
                                           persona_instance_id=owner[1], message=text,
                                           client_message_id=f"notice-{uuid.uuid4().hex[:16]}")
    finally:
        _inline_turn.reset(token)
    if inline.outcome is None:
        logger.warning("operator_gateway_notice_not_run root=%s ok=%s", actor.root, ok)
        return _empty_turn(kwargs)
    return drop_harness_steer(inline.outcome[0], actor.key)


def inline_turn(request: Any) -> _Inline | None:
    """The gateway turn this thread is running for ``request``'s chat, else None: the runner then runs
    the request's execution on that turn's agent instead of submitting it."""

    inline = _inline_turn.get()
    if inline is None or inline.outcome is not None:
        return None
    if not request.session_id or request.session_id not in {inline.key, getattr(inline.agent, "session_id", None)}:
        return None
    return inline


def _expect_settle(peer: _StorePeer, sid: str, turn: _Turn) -> None:
    with _lock:
        if peer.closed:
            turn.settled.set()
            turn.released.set()
        else:
            peer.settling[sid] = turn


def _take_pending(peer: _StorePeer, sid: str) -> _Turn | None:
    """Claim the oldest turn for this transport and session, once, for its door or a refusal."""
    with _lock:
        queue = peer.pending.get(sid)
        if not queue:
            return None
        turn = queue.popleft()
        if not queue:
            peer.pending.pop(sid, None)
        return turn


# ── the actor: a gateway session per chat root ──────────────────────────────


def _gateway_call(peer: _StorePeer, method: str, params: dict, *, timeout: float = 60) -> dict:
    """One gateway request; a refusal is the runner's typed error, naming what the gateway said."""

    from agent_runtime.conversations.model import ConversationError
    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

    try:
        return peer.transport.call(method, params, timeout=timeout)
    except ConversationError as exc:
        if method == "session.resume" and exc.native_code == 4009:
            from agent_runtime.persona_chat_continuity.lease import PersonaChatBusyError

            raise PersonaChatBusyError(params["session_id"]) from exc
        detail = (f"{method} refused: {exc} native_code={getattr(exc, 'native_code', None)} "
                  f"native_message={getattr(exc, 'native_message', None)}")
        logger.warning("operator_gateway_refused %s", detail)
        raise ProfileRunnerError(detail) from exc


def _gateway_peer(home: Path) -> _StorePeer:
    from agent_runtime.conversations.in_process_peer import start_in_process_worker
    from agent_runtime.conversations.model import ConversationError
    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

    with _lock:
        peer = _peers.get(home)
        needs_start = peer is None or (peer.opened.done() and not peer.transport.alive)
        if needs_start:
            peer = _peers[home] = _StorePeer(home)
    # Publish the reservation before the handshake. Other homes can start and callbacks can run
    # while this home's callers wait for the same native transport (or the same refusal).
    if needs_start:
        try:
            worker = start_in_process_worker(home, receive=functools.partial(_on_frame, peer),
                                             lost=functools.partial(_on_lost, peer))
        except BaseException as exc:
            _on_lost(peer)
            peer.opened.set_exception(exc)
        else:
            peer.opened.set_result(worker)
    try:
        peer.opened.result()
    except ConversationError as exc:
        raise ProfileRunnerError(f"could not open the chat's gateway: {exc}") from exc
    return peer


def _store_home(execution: Any) -> Path:
    """The profile home whose store holds the chat (the runner's ``session_db``), else the head's."""

    from agent_runtime.upstream_doors import session_store_path

    path = session_store_path(getattr(execution.runner, "_session_db", None))
    if path:
        return Path(path).parent.resolve()
    from agent_runtime.install_roots import get_hermes_head_home

    return Path(get_hermes_head_home()).resolve()


def _on_frame(peer: _StorePeer, frame: dict) -> None:
    params = frame.get("params") if isinstance(frame.get("params"), dict) else {}
    kind = params.get("type")
    sid = str(params.get("session_id") or "")
    if kind == "session.info":
        # The gateway's end-of-turn info: emitted after the turn's goal judge, before any follow-up.
        with _lock:
            settled = peer.settling.pop(sid, None)
        if settled is not None:
            settled.settled.set()
        return
    if kind != "error":
        return
    payload = params.get("payload") if isinstance(params.get("payload"), dict) else {}
    turn = _take_pending(peer, sid)
    if turn is None:
        return
    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

    turn.error = ProfileRunnerError(str(payload.get("message") or "the gateway refused the turn"))
    turn.settled.set()
    turn.done.set()


def _on_lost(peer: _StorePeer) -> None:
    with _lock:
        peer.closed = True
        if _peers.get(peer.home) is peer:
            _peers.pop(peer.home)
        for key, actor in list(_actors.items()):
            if actor.peer is peer:
                actor.closed = True
                del _actors[key]
        turns = [turn for queue in peer.pending.values() for turn in queue]
        peer.pending.clear()
        for turn in peer.settling.values():
            turn.settled.set()
            turn.released.set()
        peer.settling.clear()
    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

    for turn in turns:
        turn.error = ProfileRunnerError("the gateway engine stopped before the turn ran")
        turn.settled.set()
        turn.done.set()


def _actor_key(home: Path, root: str | None, tip: str) -> tuple[Path, str]:
    return home, root or tip


class _SessionActor:
    """The operator attachment owned by this actor in its store gateway."""

    def __init__(self, sid: str, key: str, peer: _StorePeer, root: str | None) -> None:
        self.sid, self.key, self.peer, self.root = sid, key, peer, root
        self.home = peer.home
        self.closed = False

    def close(self) -> None:
        """Retire the operator attachment; gateway teardown owns agent resources."""
        with _lock:
            if self.closed:
                return
            self.closed = True
            key = _actor_key(self.home, self.root, self.key)
            if _actors.get(key) is self:
                _actors.pop(key)
        worker = self.peer.transport
        if worker.alive:
            worker.release_session(self.sid)


def open_actor(execution: Any) -> Any:
    """Open the chat's gateway session, building its agent through ``execution``; return the agent.

    The session is resumed on the chat's native tip (the session the turn's rows go to), in the store
    that holds it, so the gateway's session key, history and goal are the chat's own.
    """

    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError

    request = execution.request
    tip = request.session_id or request.root_chat_session_id
    if not tip:
        raise ProfileRunnerError("only a chat's turn runs on a gateway session")
    home = _store_home(execution)
    _ensure_session_row(execution, home, tip)
    key = _actor_key(home, request.root_chat_session_id, tip)
    with _lock:
        previous = _actors.get(key)
    if previous is not None:
        # One session per key: the gateway would hand the old one back (a fresh-actor turn, or a
        # rebuild whose old actor the registry retires after its factory returns).
        previous.close()
    peer = _gateway_peer(home)
    build = _Build(execution, peer)
    token = _building.set(build)
    try:
        result = _gateway_call(peer, "session.resume", {"session_id": tip, "source": OPERATOR_SOURCE,
                                                "eager_build": True, "omit_messages": True, "require_new": True}, timeout=600)
    except ProfileRunnerError:
        if build.error is not None:
            # The construction's own failure, not the gateway's 5000 around it.
            raise build.error from None
        raise
    finally:
        _building.reset(token)
    agent = build.agent
    sid = str(result.get("session_id") or "")
    if agent is None or getattr(agent, "_operator_gateway_sid", None) != sid:
        raise ProfileRunnerError("the gateway opened an operator session without its requested agent")
    actor = _SessionActor(sid, tip, peer, request.root_chat_session_id)
    with _lock:
        if peer.closed or _peers.get(home) is not peer:
            raise ProfileRunnerError("the chat's gateway session is gone")
        _actors[key] = actor
    agent._operator_gateway_actor = actor
    return agent


def _ensure_session_row(execution: Any, home: Path, tip: str) -> None:
    """The tip's row in its store: the gateway resumes only a stored session. An operator chat's root is
    minted with its row (``persona_chat_continuity.mint_receipts``); a run on a session nothing minted
    gets the row the agent would write at its first message. A stored mint placeholder prompt is cleared."""

    from persistence.conversation.sessions import NewSession
    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.upstream_doors import session_store
    from agent_runtime.agents import PERSONA_CHAT_SCRATCH_SOURCE

    # The runner's ``_session_db`` is the storage interface handle upstream's gateway keeps.
    db = getattr(execution.runner, "_session_db", None)
    owned = open_persistence(profile_scope(home=home)) if db is None else None
    try:
        store = session_store(owned if owned is not None else db)
        if store.sessions.get(tip) is None:
            store.sessions.create(NewSession(session_id=tip, source=PERSONA_CHAT_SCRATCH_SOURCE))
        else:
            # A chat still holding the old mint placeholder builds its agent's prompt on this turn
            # instead of replaying the placeholder (RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-…).
            from agent_runtime.persona_chat_durability import heal_mint_stub_prompt

            heal_mint_stub_prompt(store, tip)
    finally:
        if owned is not None:
            owned.close()


def has_open_session(root: str) -> bool:
    """Whether chat ``root`` has an open engine session (its completions are then the engine poller's)."""

    with _lock:
        return any(actor.root == root and not actor.closed for actor in _actors.values())


# ── the caller ──────────────────────────────────────────────────────────────


def run_turn(execution: Any, agent: Any) -> tuple[Any, Any, dict]:
    """Submit one operator turn to ``agent``'s gateway session and wait for the door's outcome."""

    from agent_runtime.chat_turn.engine.profile_runner.errors import ProfileRunnerError
    from agent_runtime.vocabulary import positive_float

    actor = getattr(agent, "_operator_gateway_actor", None)
    if actor is None:
        raise ProfileRunnerError("the chat's gateway session is gone")
    # No text of its own: the gateway writes no submit row, the door supplies the composed message,
    # and the agent writes the turn's user row as the operator lane always has (one transcript).
    turn = _Turn(execution, "", agent=agent, home=actor.home)
    turn.goal_before = _goal_mark(actor.home, getattr(agent, "session_id", None))
    root = execution.request.root_chat_session_id
    cmid = execution.request.client_message_id
    with _lock:
        if actor.closed or actor.peer.closed:
            raise ProfileRunnerError("the chat's gateway session is gone")
        actor.peer.pending.setdefault(actor.sid, deque()).append(turn)
        if root:
            _last_turn[root] = turn
        if cmid:
            _unreleased[str(cmid)] = turn
        else:
            turn.released.set()
    try:
        reply = _gateway_call(actor.peer, "prompt.submit", {"session_id": actor.sid, "text": "", "queued": True})
    except BaseException:
        _withdraw(actor.peer, actor.sid, turn)
        raise
    if reply.get("status") not in {"streaming", "queued"}:
        _withdraw(actor.peer, actor.sid, turn)
        raise ProfileRunnerError(f"the gateway did not take the turn: {reply.get('status')}")
    wall = positive_float(execution.request.max_wall_seconds)
    if not turn.done.wait(None if wall is None else wall + _WAIT_GRACE_SECONDS):
        _withdraw(actor.peer, actor.sid, turn)
        turn.settled.set()
        raise ProfileRunnerError("the gateway never ran the turn")
    if turn.error is not None:
        raise turn.error
    return turn.outcome


def _withdraw(peer: _StorePeer, sid: str, turn: _Turn) -> None:
    with _lock:
        queue = peer.pending.get(sid)
        if queue and turn in queue:
            queue.remove(turn)
            if not queue:
                peer.pending.pop(sid, None)


# ── the goal loop: the gateway judges, the operator lane continues ──────────


def _goal_mark(home: Path | None, key: str | None) -> tuple | None:
    """``(turns_used, last_turn_at, status, last_verdict, last_reason)`` of the chat goal on ``key``, read
    in the chat's store (``home``), where the gateway's judge writes it."""

    if not key:
        return None
    from hermes_cli.goals import load_goal

    from agent_runtime.install_roots import process_home_scope

    with contextlib.nullcontext() if home is None else process_home_scope(home):
        state = load_goal(key)
    if state is None:
        return None
    return (state.turns_used, state.last_turn_at, state.status, state.last_verdict, state.last_reason)


def _not_judged(status: Any) -> dict:
    return {"status": status, "should_continue": False, "continuation_prompt": None, "verdict": "waiting",
            "reason": "the turn engine did not judge this turn", "message": ""}


class EngineJudgedGoal:
    """A chat's goal whose judge is the turn engine's goal loop (one loop for every chat).

    Everything is the chat's goal (``chat_goal.manager``) except :meth:`evaluate_after_turn`, which
    asks nobody: it waits for the gateway to settle the chat's latest turn and answers the decision its
    judge left on the goal (``GoalState.last_verdict`` / ``status``), or a ``waiting`` decision when the
    judge did not run on that turn (a failed or stopped turn, no active goal).
    """

    def __init__(self, root: str) -> None:
        import agent_runtime.chat_turn.engine.chat_goal as chat_goal

        self._root = root
        self._goal = chat_goal.manager(root)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._goal, name)

    def evaluate_after_turn(self, last_response: str = "", **_ignored: Any) -> dict:
        with _lock:
            turn = _last_turn.get(self._root)
        status = getattr(getattr(self._goal, "state", None), "status", None)
        if turn is None:
            return _not_judged(status)
        turn.settled.wait(JUDGE_WAIT_SECONDS)
        after = _goal_mark(turn.home, getattr(turn.agent, "session_id", None))
        if after is None or turn.goal_before is None or after[:2] == turn.goal_before[:2]:
            return _not_judged(after[2] if after else status)
        _turns, _at, status, verdict, reason = after
        return {"status": status, "should_continue": status == "active" and verdict == "continue",
                "continuation_prompt": None, "verdict": verdict, "reason": reason, "message": reason or ""}


def engine_judged_goals(root: str) -> EngineJudgedGoal:
    """The goal source the operator's goal loop reads (``PersonaTurnExecutor``'s default)."""

    return EngineJudgedGoal(root)


def release_turn(client_message_id: str | None) -> None:
    """The operator lane settled the turn ``client_message_id``: the gateway may go on and judge it."""

    if not client_message_id:
        return
    with _lock:
        turn = _unreleased.pop(str(client_message_id), None)
    if turn is not None:
        turn.released.set()


def _mark_checking(turn: _Turn) -> None:
    """A Work run's pass that just ended is listed as checking before the gateway's judge is asked
    (``goal_turns._checked`` binds the same mark when the settle reads the decision)."""

    import time

    import agent_runtime.chat_turn.engine.chat_goal as chat_goal

    root = turn.execution.request.root_chat_session_id
    bound = chat_goal.binding(root) if root else None
    if bound is not None and not bound.stopping:
        chat_goal.bind(bound.advanced(checking_since=time.time()))
