"""A paired install's request, run here on its target's chat owner (``peer.agent_chat.execute`` and ``.cancel``).

The request's own admission, ``dispatch:<install>:<its request id>`` sent by that install's proven identity
(``on_owner.agent_subject``), is its receipt: asked again it is found there and never runs twice, and a stop goes to it.
This process only remembers what it is running now (:data:`_RUNNING`), for a stop or a repeat that comes before the
admission. The asking install is the one the connection proved, never a parameter, and everything it may reach is its own:

- a chat it made itself (:func:`_its_chat`), checked again before the reply leaves;
- the answer to its own request (:func:`accept_peer_request`);
- a question an agent here asked it (``question_asked_back``);
- the turn it asked for (:func:`stop_peer_request`).
"""

from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from agent_runtime.agent_requests.on_owner import (
    _WAKE_S, _author, _due_now, _standing, _target_home, agent_subject)
from agent_runtime.agent_requests.owner_route import SendRefused
from agent_runtime.vocabulary import (
    PEER_CANCEL_ALREADY_FINISHED, PEER_CANCEL_NOT_RUNNING, PEER_CANCEL_STOPPING, PEER_REQUESTED_BY_PREFIX,
    PERSONA_INSTANCE_ID_PREFIX, register_process_state)

if TYPE_CHECKING:
    from agent_runtime.turn_run import PeerChatSend

logger = logging.getLogger(__name__)

__layer__ = "lanes"
__all__ = ["accept_peer_request", "stop_peer_request"]

#: The requests this process runs now, by submission id -> set once the asking install stopped it.
_RUNNING: dict[str, threading.Event] = {}
_LOCK = threading.Lock()
register_process_state(__name__, _RUNNING.clear, holds=("_RUNNING",))


def _submission(peer: str, turn_request_id: str) -> str:
    return f"dispatch:{peer}:{turn_request_id}"


def _admitted(peer: str, submission_id: str) -> tuple[Path, Any] | None:
    """``(home, admission)`` of the request here. A store that does not read raises: it may hold it."""

    from persistence_assembly import open_persistence_reader

    from agent_runtime.store import owner_homes

    for home in owner_homes():
        with open_persistence_reader(home) as db:
            if rows := db.admissions.match(request_id=submission_id, principal_id=agent_subject(peer, peer)):
                return home, rows[-1]
    return None


def _its_chat(send: PeerChatSend, peer: str) -> str | None:
    """The chat the request goes on in: the one that asked the question it answers, the one it names, else its newest
    with that agent. None opens a new one. Any that another install, account or person made is ``foreign_session``."""

    from agent_runtime.turn_requests import CLARIFY_TOKEN_FOREIGN
    from agent_runtime.turn_run import question_asked_back
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.chat_history import peer_chat_selection, require_peer_chat

    chat = send.session_id or None
    if send.clarify_token:
        asked = question_asked_back(send.clarify_token) or {}
        # One refusal for an unknown question and another's, so a peer never learns that one exists.
        # MUTATION: take any question and test_a_paired_computer_reaches_only_its_own's second one answers it.
        if asked.get("requested_by") != f"{PEER_REQUESTED_BY_PREFIX}{peer}":
            raise SendRefused("invalid params: clarify_token names no question an agent of this install asked you; "
                              "answer in their thread with session_id instead", CLARIFY_TOKEN_FOREIGN)
        if chat and chat != asked["chat_session_id"]:
            raise ConversationOwnerError("foreign_session")
        chat = asked["chat_session_id"]
    if not chat and not send.new_session:
        chat = peer_chat_selection(send.target, peer)
    if chat:
        # MUTATION: skip it and the same test's second install goes on in the first one's chat.
        require_peer_chat(chat, peer)
    return chat


def accept_peer_request(send: PeerChatSend, emit: Callable[[dict[str, Any]], Any],
                        acknowledge: Callable[[dict[str, Any]], Any], running_work: Callable[[], dict[str, Any]]) -> None:
    """``acknowledge`` the request install ``send.peer_install_id`` asked for, then run it on a thread of its own and
    ``emit`` its reply. A repeat is acknowledged with the ``answer`` once there is one, and runs nothing.
    ``running_work`` reads the list of what runs now, for the jobs its turn leaves behind."""

    from agent_runtime.turn_requests import PEER_CHAT_EXECUTE_METHOD
    from agent_runtime.chat_history import require_peer_chat

    peer = send.peer_install_id
    submission_id, chat = _submission(peer, send.turn_request_id), _its_chat(send, peer)
    ack = {"turn_request_id": send.turn_request_id, "accepted": True, "state": "accepted", "verb": PEER_CHAT_EXECUTE_METHOD,
           "request_id": f"peer-{uuid.uuid4().hex[:16]}", "peer": peer, "idempotent_replay": True, "settled": False,
           "answer": None, **({"correlation_id": send.correlation_id} if send.correlation_id else {})}
    with _LOCK:
        running = submission_id in _RUNNING
        if not running and (held := _admitted(peer, submission_id)) is None:
            stopped = _RUNNING[submission_id] = threading.Event()
    if running or held is not None:
        if not running:
            # MUTATION: skip it and test_a_paired_computer_reaches_only_its_own's chat that changed hands still answers.
            require_peer_chat(held[1].target_session_id, peer)
            result = _standing(held[0], submission_id, held[1].principal_id)[1]
            if result is None:
                _wake(held)
            else:
                ack.update(settled=True, answer=_peer_turn_answer(result, held[1].target_session_id, running_work))
        acknowledge(ack)
        return
    acknowledge({**ack, "idempotent_replay": False})
    context = contextvars.copy_context()  # who asks, as the connection proved it
    threading.Thread(target=context.run, args=(_run_and_reply, send, submission_id, chat, stopped, ack["request_id"], emit,
                                               running_work), daemon=True, name=f"agent-request-from-{submission_id[-28:]}").start()


def _run_and_reply(send: PeerChatSend, submission_id: str, chat: str | None, stopped: threading.Event, request_id: str,
                   emit: Callable[[dict[str, Any]], Any], running_work: Callable[[], dict[str, Any]]) -> None:
    from agent_runtime.chats import ConversationOwnerError
    from agent_runtime.chat_history import require_peer_chat

    try:
        try:
            answer = _run_peer_turn(send, submission_id, chat, stopped, running_work)
        except Exception as exc:  # the asker is told rather than left waiting
            logger.exception("the request %s of a paired install failed", submission_id)
            answer = _peer_turn_answer({"state": "error", "error": f"{type(exc).__name__}: {exc}"}, chat, running_work)
        if answer.get("session_id"):
            # MUTATION: skip it and the chat that changed hands while its turn ran still sends the reply.
            require_peer_chat(answer["session_id"], send.peer_install_id)
        for line in json.dumps(answer, indent=2, ensure_ascii=False).splitlines():
            emit({"id": request_id, "event": "line", "line": line})
        emit({"id": request_id, "event": "exit", "code": 0 if answer.get("ok") else 2})
    except ConversationOwnerError:
        logger.warning("the chat of request %s is not that install's any more: its reply is not sent", submission_id)
    except Exception:  # its connection is gone; it asks again
        logger.info("the reply to request %s did not reach its install", submission_id, exc_info=True)
    finally:
        with _LOCK:
            _RUNNING.pop(submission_id, None)


def _run_peer_turn(send: PeerChatSend, submission_id: str, chat: str | None, stopped: threading.Event,
                   running_work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """The turn, on its target's chat owner, waited out; the payload its caller reads."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError, GatewayUnavailableError

    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.turn_requests import submit_lent_run
    from agent_runtime.agent_requests.chat_turn_target import run_turn_target
    from agent_runtime.agent_requests.agent_chat.threads import resolve_chat_lane_target
    from agent_runtime.agent_requests.dispatch_session_policy import derive_dispatch_title

    peer, asked = send.peer_install_id, send.turn_request_id
    instance = send.target if send.target.startswith(PERSONA_INSTANCE_ID_PREFIX) else None
    # No agent loop, no request too deep, no retired target or one that names two agents.
    admitted = run_turn_target(SimpleNamespace(persona_id=send.target, persona_instance_id=instance, session_id=chat,
                                               requested_by=f"{PEER_REQUESTED_BY_PREFIX}{peer}"))
    if not admitted.get("ok"):
        return admitted
    target, refusal = resolve_chat_lane_target(admitted.get("persona_instance_id") or send.target)
    if refusal is not None:
        return json.loads(refusal)
    client, subject = AuthorityClient(), agent_subject(peer, peer)
    try:
        home = _target_home(target.persona)
        if not chat:
            chat = client.create_chat(home, target.instance_id, title=send.title or derive_dispatch_title(send.message),
                                      request_id=f"peer-open-{peer}-{asked}", peer_install_id=peer)
        if stopped.is_set():
            return _peer_turn_answer({"state": "cancelled", "error": "the request was stopped before it ran"}, chat, running_work)
        receipt = submit_lent_run(client, home, chat, send.message, subject=subject, submission_id=submission_id,
                                  turn_author=_author(peer, _install_name(peer)), max_wall_seconds=send.max_seconds,
                                  lead=f"install:{peer}")
    except (GatewayRPCError, GatewayUnavailableError, SendRefused) as refused:
        return _peer_turn_answer({"state": "error", "error": f"{refused}; nothing ran."}, chat, running_work)
    withdrawn = False
    while (answer := _standing(home, submission_id, subject)[1]) is None:
        time.sleep(1.0)
        try:
            if stopped.is_set() and not withdrawn:
                client.withdraw(home, chat, receipt["admission_id"])
                withdrawn = True
            elif _due_now("wake", submission_id, _WAKE_S):
                client.receipt(home, chat, receipt["admission_id"])
        except (GatewayClientError, TimeoutError):  # asked again on a later round
            logger.info("the owner of chat %s does not answer yet", chat)
    return _peer_turn_answer(answer, chat, running_work)


def _wake(held: tuple[Path, Any]) -> None:
    """Start the chat's owner again if it ended with the request queued or running."""

    from hermes_cli.gateway_client import GatewayClientError

    from agent_runtime.turn_requests import AuthorityClient

    home, row = held
    if _due_now("wake", row.request_id, _WAKE_S):
        try:
            AuthorityClient().receipt(home, row.target_session_id, row.admission_id)
        except (GatewayClientError, TimeoutError):
            logger.info("the owner of chat %s does not answer yet", row.target_session_id)


def _install_name(peer: str) -> str:
    from agent_runtime.devices import peer_store_root, usable_peers

    return next((str(row.record.display_name) for row in usable_peers(peer_store_root())
                 if row.record.peer_install_id == peer), "")


def _peer_turn_answer(result: dict[str, Any], session_id: str | None,
                      running_work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    from agent_runtime.agent_requests.ending import still_running
    from agent_runtime.chat_media import mint_reply_media
    from agent_runtime.chat_turn import ChatErrorKind
    from agent_runtime.vocabulary import clip_display_text

    ok = result["state"] == "completed"
    # A request that may have run needs a new id to be sent again; any other failure needs something changed first.
    kind, retry = ((str(ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN), "new_send") if result["state"] == "unknown"
                   else ("agent_request_failed", "fix_first"))
    payload = {"ok": ok, "capability_id": "mission.chat.message", "session_id": session_id,
               "reply": result.get("reply") or "", "state": result["state"],
               **({"clarify_request": asked} if (asked := result.get("clarify_request")) else {}),
               # The pictures the reply names, by handle: only this computer holds them.
               **({"media": pictures} if (pictures := mint_reply_media(result.get("reply"))) else {}),
               # A turn that answered may still have stopped at its limit of steps.
               **({"error": clip_display_text(why, 600)} if (why := result.get("error")) else {}),
               **({} if ok else {"error_kind": kind, "stopped": result["state"] == "cancelled",
                                  "retry": retry, "retryable": False})}
    if jobs := still_running(result.get("started") or {}, {session_id, result.get("target_session_id")}, running_work):
        payload["background_jobs"] = [{**job, "command": clip_display_text(job["command"], 160)} for job in jobs]
    return payload


def stop_peer_request(peer: str, turn_request_id: str) -> dict[str, Any]:
    """Stop the turn install ``peer`` asked for; what it wrote so far is kept. ``not_running`` for an id that install
    never sent, whoever else did."""

    from agent_runtime.turn_requests import AuthorityClient

    submission_id = _submission(peer, turn_request_id)
    with _LOCK:
        if (stopped := _RUNNING.get(submission_id)) is not None:
            stopped.set()
    held = _admitted(peer, submission_id)
    if held is None:
        return {"outcome": PEER_CANCEL_NOT_RUNNING if stopped is None else PEER_CANCEL_STOPPING, "owner_observed": False}
    home, row = held
    result = _standing(home, submission_id, row.principal_id)[1]
    if result is not None:
        return {"outcome": PEER_CANCEL_ALREADY_FINISHED, "exit_code": 0 if result["state"] == "completed" else 2}
    AuthorityClient().withdraw(home, row.target_session_id, row.admission_id)
    return {"outcome": PEER_CANCEL_STOPPING, "owner_observed": True}
