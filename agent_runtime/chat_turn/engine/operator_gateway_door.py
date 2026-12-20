"""The fork seams the gateway calls on an operator chat: building its agent, pinning its model, the turn door.

Holds :func:`construct` (the gateway's agent build for an operator session) with the transport guard
:func:`refuse_an_unshipped_transport`; :func:`pin_session` (before each turn); ``_install_door``, which wraps the
agent's ``run_conversation`` so the turn's policy runs around the real call; and the turns the gateway starts by
itself on an operator chat (``_gateway_turn``: a goal continuation runs nothing, a claimed completion is delivered
and run inline, :func:`inline_turn`).
"""

from __future__ import annotations

import contextlib
import functools
import logging
from contextvars import ContextVar
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import register_process_state
from agent_runtime.chat_turn.engine.operator_gateway_goal import RELEASE_WAIT_SECONDS, _mark_checking
from agent_runtime.chat_turn.engine.operator_gateway_records import (
    _building,
    _lock,
    _StorePeer,
    _take_pending,
    _Turn,
    is_operator,
)
from agent_runtime.chat_turn.engine.operator_harness_notice import (
    _REPEAT_LIMIT,
    _REPEAT_WINDOW_SECONDS,
    _repeat_refused,
    drop_harness_steer,
    is_harness_notice,
)

__layer__ = "lanes"
__all__ = ["bind_gateway_delivery", "construct", "inline_turn", "pin_session", "refuse_an_unshipped_transport"]

logger = logging.getLogger(__name__)


class _GatewayDelivery:
    """How a completion the gateway claimed for an operator chat is delivered: the dispatch feature's root-owner
    proof (``dispatch_delivery.forge.sender_persona``) and its forge (``forge_delivery_turn``), bound at the process
    start (``install_harness_globals``) so the agent run names no feature above it. Unbound, nothing is delivered:
    the turn runs empty, as for a chat no persona owns."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        #: ``sender_persona(root)``: ``(persona_id, persona_instance_id)`` owning the root, or None.
        self.owner_of: Callable[[str], tuple[str, str] | None] | None = None
        #: ``forge_delivery_turn(**fields)``: ``(ok, payload)``.
        self.forge: Callable[..., tuple[bool, Any]] | None = None


_DELIVERY = _GatewayDelivery()
register_process_state(__name__, _DELIVERY.reset, holds=("_DELIVERY",))


def bind_gateway_delivery(*, owner_of: Callable[[str], tuple[str, str] | None],
                          forge: Callable[..., tuple[bool, Any]]) -> None:
    """Bind the root-owner proof and the forge a gateway-claimed completion is delivered through."""

    _DELIVERY.owner_of, _DELIVERY.forge = owner_of, forge

#: The agent whose door this thread is inside: the execution's own call into it passes straight through.
_inline: ContextVar[Any] = ContextVar("operator_gateway_inline_agent", default=None)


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
    from agent_runtime.providers import ProviderDependencyError
    from agent_runtime.vocabulary import ModelChoice

    provider = str(getattr(agent, "provider", "") or "")
    summary = (f"This build of the agent engine cannot send {mode} requests (no transport for it is "
               f"installed), so {provider or 'this provider'}'s models cannot run here. Choose a model from "
               f"another provider, or update Eternia.")
    raise ProviderDependencyError(
        f"Harness provider dependency preflight failed before token spend: no transport for {mode}",
        choice=ModelChoice(provider=provider or None, model=getattr(agent, "model", None), api_mode=mode),
        issues=[{"kind": "runtime_dependency_missing", "package": f"agent.transports ({mode})", "summary": summary}],
    )


def pin_session(session: dict | None) -> None:
    """Before an operator session's turn (``worker_app_functions.bind_app_function_turn``): its agent runs the model the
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

    owner_of, forge_delivery_turn = _DELIVERY.owner_of, _DELIVERY.forge
    if owner_of is None or forge_delivery_turn is None:
        logger.warning("operator_gateway_notice_unbound root=%s: no delivery is bound in this process", actor.root)
        return _empty_turn(kwargs)
    owner = owner_of(actor.root) if actor.root else None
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
