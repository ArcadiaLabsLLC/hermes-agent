"""A request to another agent here: one queued message on the target's chat, and one reply back.

Owner ruling 2026-12-20 (row ``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``): a request
is an ordinary queued send on the target's real chat root (``chat_root_send_queue``), naming the request
under :data:`REQUEST_ORIGIN_KEY`; the queued-send runner holds it while the target is busy, runs it, and
survives a restart. When it settles, :func:`reply_to_sender` queues one delivery turn on the sender's
root carrying the answer. There is no request record: what is waiting or running is read off the queue.

Map: ``agent_runtime/running_work/dispatch/agent_chat_dispatch/__init__.py``.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from agent_runtime.running_work.dispatch.agent_chat_dispatch.outcome import _detached_error_text

logger = logging.getLogger(__name__)

__layer__ = "lanes"

#: The origin key a request's queued send carries: who asked whom, for what, from which turn.
REQUEST_ORIGIN_KEY = "agent_request"
#: The ``turn_request_id`` a request's turn runs under (here and on a paired install's ``peer.agent_chat.*``).
DISPATCH_TURN_REQUEST_PREFIX = "agent-dispatch-"

CANCEL_STOPPING = "stopping"
CANCEL_CANCELLED = "cancelled"
CANCEL_ALREADY_FINISHED = "already_finished"


def mint_dispatch_id() -> str:
    """A request handle. Short, opaque, and stable across processes."""

    return f"dispatch-{uuid.uuid4().hex[:12]}"


def dispatch_turn_request_id(dispatch_id: str) -> str:
    """The turn request id a request's turn runs under."""

    return f"{DISPATCH_TURN_REQUEST_PREFIX}{dispatch_id}"


def dispatch_id_of_turn_request(turn_request_id: Any) -> str:
    """:func:`dispatch_turn_request_id`'s inverse; ``""`` for any other turn."""

    text = str(turn_request_id or "").strip()
    return text[len(DISPATCH_TURN_REQUEST_PREFIX):] if text.startswith(DISPATCH_TURN_REQUEST_PREFIX) else ""


def delivery_client_message_id(dispatch_id: str) -> str:
    """The reply's client message id: its key in the sender's queue and journal, so it runs once."""

    return f"dispatch-delivery-{dispatch_id}"


def target_root(target: Any, *, session_id: str | None, clarify_token: str | None, new_session: bool | None,
                title: str | None, message: str, dispatch_id: str) -> str:
    """The target's chat root the request is queued on: the clarify ticket's thread, the named thread,
    the target's current thread when the thread policy continues, else a fresh thread minted now."""

    if clarify_token:
        from agent_runtime.chat_turn import clarify_asking_turn

        bound = str((clarify_asking_turn(clarify_token) or {}).get("chat_session_id") or "")
        if bound:
            return bound
    if session_id:
        return str(session_id)
    from agent_runtime.running_work.dispatch.dispatch_session_policy import (
        derive_dispatch_title,
        resolve_dispatch_session_decision,
    )

    if not resolve_dispatch_session_decision(session_id=None, new_session=new_session).mint and target.default_session:
        return str(target.default_session)
    from agent_runtime.chats import OpenChatAsk, open_persona_chat

    _code, payload, _plain = open_persona_chat(OpenChatAsk(
        persona_id=target.persona, persona_instance_id=target.instance_id, new_session=True,
        idempotency_key=f"dispatch-open-{dispatch_id}", title=title or derive_dispatch_title(message),
        requested_by=f"dispatch:{dispatch_id}",
    ))
    root = str((payload or {}).get("session_id") or "").strip()
    if not root:
        raise RuntimeError(str((payload or {}).get("error") or "opening the target's chat returned no session"))
    return root


def queue_request(*, dispatch_id: str, target: Any, root: str, message: str, title: str | None,
                  max_seconds: float, sender_root: str, chain: list[str], parent_turn_id: str,
                  notify_operator: bool, clarify_token: str | None) -> Any:
    """Queue the request on the target's root and wake the runner; the queue entry. Idempotent by its id."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue
    from agent_runtime.chat_turn import wake_queued_send_runner

    cmid = dispatch_turn_request_id(dispatch_id)
    request = {
        "dispatch_id": dispatch_id, "sender_root": sender_root, "parent_turn_id": parent_turn_id,
        "target_persona": target.persona, "target_instance_id": target.instance_id or "",
        "title": title or "", "ask": message[:4000], "notify_operator": bool(notify_operator),
        "dispatched_at": time.time(),
    }
    args = dict(
        persona_id=target.persona, persona_instance_id=target.instance_id, session_id=root,
        clarify_token=clarify_token or None, new_session=False, task_id=None, goal_id=None, title=title or None,
        message=message, provider=None, model=None, use_agent_default=False, surface_prompt="", intent_hint="chat",
        requested_by=f"agent:{sender_root[:120]}", max_seconds=float(max_seconds), requested_by_session=sender_root,
        relay_chain=[str(item) for item in chain if str(item).strip()], relay_deadline_epoch=None,
    )
    origin = {REQUEST_ORIGIN_KEY: request, "owner": None, "gateway": False}
    entry, _position, _replay = send_queue.enqueue(root, cmid, {**args, send_queue.ORIGIN_ARG: origin})
    wake_queued_send_runner()
    return entry


def request_of(entry: Any) -> dict[str, Any] | None:
    """The request a queued send carries, or None for any other send."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    request = (entry.args.get(send_queue.ORIGIN_ARG) or {}).get(REQUEST_ORIGIN_KEY)
    return request if isinstance(request, dict) and request.get("dispatch_id") else None


def in_flight_requests() -> list[Any]:
    """Every request waiting or running on this store, oldest first: the queue's, then those on the session owner."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue
    from agent_runtime.running_work.dispatch.owner_route import owner_route

    queued = [entry for entry in send_queue.entries_from(REQUEST_ORIGIN_KEY) if request_of(entry) is not None]
    return queued + owner_route().owner_requests()


def find_request(dispatch_id: str) -> Any | None:
    return next((entry for entry in in_flight_requests()
                 if request_of(entry)["dispatch_id"] == str(dispatch_id or "")), None)


def reply_to_sender(entry: Any, exit_code: int, payload: dict[str, Any] | None) -> bool:
    """``RunnerPolicy.on_settle`` for a request: queue its one reply on the sender's root. False for any other
    send, or when no agent owns the sender's root any more (dropped with a warning). Never raises."""

    request = request_of(entry)
    if request is None:
        return False
    try:
        return send_reply(request, result_of(exit_code, payload, entry.root_session_id,
                                             started_at=float(request.get("dispatched_at") or 0.0)))
    except Exception:
        logger.warning("the reply to request %s could not be queued", request.get("dispatch_id"), exc_info=True)
        return False


def result_of(exit_code: int, payload: dict[str, Any] | None, root: str, *, started_at: float = 0.0) -> dict[str, Any]:
    """What the target's turn came back with, in the words the reply block reads."""

    from agent_runtime.chat_turn import ChatErrorKind, TurnVisibility

    payload = payload or {}
    if not payload:
        return {"state": "error", "error": "the request's turn failed before it replied", "target_session_id": root}
    kind = str(payload.get("error_kind") or "")
    ok = bool(payload.get("ok")) and exit_code == 0
    state = ("cancelled" if payload.get("stopped") else "completed" if ok
             else "unknown" if kind == ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN else "error")
    return {
        "state": state,
        "reply": str(payload.get("reply") or ""),
        "error": "" if ok else ("the request was stopped before it replied" if state == "cancelled"
                                else _detached_error_text(payload)),
        "target_session_id": str(payload.get("session_id") or payload.get("chat_session_id") or root),
        "visibility": TurnVisibility.from_payload(payload).as_dict(),
        "clarify_request": payload.get("clarify_request"),
        "background_jobs": jobs_left_running(payload, started_at),
    }


def send_reply(request: dict[str, Any], result: dict[str, Any]) -> bool:
    """Queue the reply turn on the sender's root, idempotent by ``delivery-<id>``; False when nobody owns it."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue
    from agent_runtime.chat_turn import wake_queued_send_runner
    from agent_runtime.running_work.dispatch.delivery_turn import (
        delivery_turn_args,
        dispatch_target_name,
        format_dispatch_delivery,
        sender_persona,
    )

    dispatch_id, sender_root = str(request["dispatch_id"]), str(request.get("sender_root") or "")
    owner = sender_persona(sender_root) if sender_root else None
    if owner is None:
        logger.warning("request %s answered, but no agent owns %r any more: its reply is dropped",
                       dispatch_id, sender_root)
        return False
    row = {**request, "state": result["state"], "result": result, "completed_at": time.time(),
           "target_session_id": result.get("target_session_id") or ""}
    cmid = delivery_client_message_id(dispatch_id)
    args = delivery_turn_args(
        root_session_id=sender_root, persona_id=owner[0], persona_instance_id=owner[1],
        message=format_dispatch_delivery(row), client_message_id=cmid, dispatch_id=dispatch_id,
        notify_operator=bool(request.get("notify_operator")), state=result["state"],
        target_session_id=row["target_session_id"], target_name=dispatch_target_name(row),
    )
    send_queue.enqueue(sender_root, cmid, {**args, send_queue.ORIGIN_ARG: {"owner": None, "gateway": False}})
    wake_queued_send_runner()
    return True


def request_cancel(dispatch_id: str, *, reason: str = "operator_cancel") -> dict[str, Any]:
    """Cancel one request. Never a bare PID kill.

    * ``stopping`` -- its turn runs: the turn's own Stop is sent, and its reply says it was stopped.
    * ``cancelled`` -- it waits in the queue: the entry goes and the sender is told it never ran.
    * ``already_finished`` -- it is no longer in the queue; its reply is (or was) delivered as usual.

    A request on a paired install is asked of that install (:func:`~.remote.request_remote_cancel`).
    """

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue
    from agent_runtime.running_work.dispatch.agent_chat_dispatch.remote import far_request, request_remote_cancel
    from agent_runtime.running_work.dispatch.owner_route import owner_route

    dispatch_id = str(dispatch_id or "")
    if (outcome := owner_route().stop_request(dispatch_id, reason=reason)) is not None:
        return {"dispatch_id": dispatch_id, "outcome": outcome, "reason": reason}
    far = far_request(dispatch_id)
    if far is not None:
        return request_remote_cancel(far, reason=reason)
    entry = find_request(dispatch_id)
    if entry is None:
        return {"dispatch_id": dispatch_id, "outcome": CANCEL_ALREADY_FINISHED}
    if entry.state == send_queue.STATE_RUNNING and interrupt_dispatch_turn(entry.client_message_id):
        return {"dispatch_id": dispatch_id, "outcome": CANCEL_STOPPING, "reason": reason}
    # MUTATION: skip this remove and test_a_cancelled_request_never_runs_and_its_sender_is_told reddens.
    if not send_queue.remove(entry.root_session_id, entry.client_message_id):
        return {"dispatch_id": dispatch_id, "outcome": CANCEL_ALREADY_FINISHED}
    send_reply(request_of(entry), {
        "state": "cancelled", "target_session_id": entry.root_session_id,
        "error": f"the request was cancelled before it ran ({reason}); nothing was delivered",
    })
    return {"dispatch_id": dispatch_id, "outcome": CANCEL_CANCELLED, "reason": reason}


def cancel_turn_requests(sender_root: str, parent_turn_id: str, *, reason: str) -> list[dict[str, Any]]:
    """Stop every request the stopped turn ``parent_turn_id`` on ``sender_root`` sent; their answers."""

    owned = [request_of(entry)["dispatch_id"] for entry in in_flight_requests()
             if request_of(entry).get("sender_root") == sender_root
             and request_of(entry).get("parent_turn_id") == parent_turn_id]
    return [request_cancel(dispatch_id, reason=reason) for dispatch_id in owned]


def interrupt_dispatch_turn(client_message_id: str) -> bool:
    """Stop a request's turn running in this process through its agent's own seam; False when none runs.

    The turn is found by its request id in the turn journal, then interrupted in
    ``live_turns`` — the seam the conversation's Stop uses.
    """

    from agent_runtime.chat_turn import interrupt_turn, turn_record_by_client_message_id
    from agent_runtime.vocabulary import safe_assignment_token

    message = str(client_message_id or "")
    try:
        record = turn_record_by_client_message_id(message)
    except Exception:
        logger.debug("request turn %s: journal not read for its stop", message, exc_info=True)
        record = None
    turn_id = str((record or {}).get("turn_id") or "")
    if turn_id and interrupt_turn(turn_id, reason="dispatch_cancel"):
        return True
    fallback = safe_assignment_token(message)
    return bool(fallback) and interrupt_turn(fallback, reason="dispatch_cancel")


def jobs_left_running(payload: dict[str, Any] | None, started_at: float) -> list[dict[str, Any]]:
    """The background processes a finished turn started and left running in this serve; ``[]`` when none.

    RT-FU-A-HELPERS-BACKGROUND-JOB-DIES-WHEN-ITS-TURN-ENDS: the job stays in the serve's process registry,
    keyed by the target's chat root, and comes back to the target as a turn of its own; this names it so
    the lead is told at once that the work goes on. ``started_at`` 0 counts every running job. Never raises.
    """

    root = str((payload or {}).get("root_chat_session_id") or (payload or {}).get("chat_session_id")
               or (payload or {}).get("session_id") or "")
    if not root:
        return []
    try:
        from terminal_backends.process_registry import process_registry

        rows = process_registry.list_sessions(session_key=root)
    except Exception:
        logger.debug("request turn on %s: its background jobs were not read", root, exc_info=True)
        return []
    age = max(0.0, time.time() - float(started_at)) + 1.0 if started_at else float("inf")
    return [{"session_id": row.get("session_id"), "command": row.get("command")}
            for row in rows
            if isinstance(row, dict) and row.get("status") == "running"
            and float(row.get("uptime_seconds") or 0) <= age]


def summarize_for_caller(entry: Any) -> dict[str, Any]:
    """The bounded shape ``agent_chat_dispatches`` returns for one request still waiting or running."""

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    request = request_of(entry) or {}
    dispatched_at = float(request.get("dispatched_at") or 0.0)
    return {
        "dispatch_id": request.get("dispatch_id"),
        "target_persona": request.get("target_persona"),
        "target_instance_id": request.get("target_instance_id") or None,
        "title": request.get("title") or None,
        "ask_excerpt": str(request.get("ask") or "")[:200],
        "state": "running" if entry.state == send_queue.STATE_RUNNING else "queued",
        "notify_operator": bool(request.get("notify_operator")),
        "dispatched_at": dispatched_at or None,
        "parent_turn_id": request.get("parent_turn_id") or None,
        "elapsed_seconds": int(max(0.0, time.time() - dispatched_at)) if dispatched_at else None,
        "session_id": entry.root_session_id,
    }
