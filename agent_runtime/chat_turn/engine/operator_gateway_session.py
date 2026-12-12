"""An operator chat's gateway session: the store's in-process gateway, the session actor on it, its frames.

Holds the gateway transport per store (``_peers``, ``_gateway_peer``) and the request onto it (``_gateway_call``);
the frames it sends back (``_on_frame``) and its loss (``_on_lost``); the session actor per store and chat
(``_actors``, ``_SessionActor``); :func:`open_actor`, which opens the chat's session and builds its agent through the
turn; the tip's stored row (``_ensure_session_row``); and :func:`has_open_session`.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn.engine.operator_gateway_records import (
    OPERATOR_SOURCE,
    _Build,
    _building,
    _lock,
    _StorePeer,
    _take_pending,
)

__layer__ = "lanes"
__all__ = ["has_open_session", "open_actor"]

logger = logging.getLogger(__name__)

_peers: dict[Path, _StorePeer] = {}
#: Operator attachments are owned per store and durable chat, across native tip rotations.
_actors: dict[tuple[Path, str], _SessionActor] = {}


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
