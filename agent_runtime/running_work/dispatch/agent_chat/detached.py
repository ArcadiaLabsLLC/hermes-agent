"""The request every agent request takes: queued on the target's chat, and ``agent_chat_dispatches``."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from types import MappingProxyType

from agent_runtime.running_work.dispatch.agent_chat.lane import refusal_json, scope_off

__layer__ = "lanes"

logger = logging.getLogger(__name__)


def _persona_of_chat_root(root_session_id) -> str:
    """The persona that owns a chat root, or ``""`` when it owns none.

    THE SAME resolver the reply routes on (``delivery_turn.sender_persona``): if this cannot name the
    sender, the reply could not land either, so the request is refused before any work runs.
    """

    try:
        from agent_runtime.running_work.dispatch.delivery_turn import sender_persona

        owner = sender_persona(str(root_session_id or ""))
    except Exception:  # pragma: no cover - defensive
        return ""
    return owner[0] if owner else ""


def _dispatch_detached(
    *,
    spec,
    persona_id,
    sender_session,
    message,
    title,
    notify_operator,
    chain,
    wall_budget,
    remote_target=None,
    parent_turn_id="",
):
    """Queue the request on the target's chat (here) or call the paired install (there); return the handle.
    While chats run on the session owner both go by :func:`..owner_route.owner_route`.

    Owner ruling 2026-12-20 (row ``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``): a
    request is an ordinary queued send on the target's real chat root, and its answer comes back as one
    reply queued on the sender's root. ``parent_turn_id`` is the sending turn
    (``relay_policy.RELAY_PARENT_TURN``), so the operator's Stop on that turn stops this request too. A
    queue that cannot take the request REFUSES the send: nothing ran, and the caller is told.
    """

    from agent_runtime.install_roots import session_owner_chats
    from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
    from agent_runtime.running_work.dispatch.owner_route import SendRefused

    dispatch_id = local.mint_dispatch_id()
    started_at = time.time()
    try:
        if remote_target is not None:
            spec.update(client_message_id=local.dispatch_turn_request_id(dispatch_id),
                        remote_install_id=remote_target.install_id,
                        remote_display_name=remote_target.display_name, remote_target=remote_target.target)
        send = _send_on_the_owner if session_owner_chats() else _send_on_the_queue
        session_id = send(dispatch_id, spec, sender_session=sender_session, notify_operator=bool(notify_operator),
                          far=remote_target is not None, chain=chain, parent_turn_id=parent_turn_id, started_at=started_at)
    except SendRefused as refused:
        return refusal_json(str(refused), error_kind=refused.kind, target_persona=persona_id)
    except Exception as exc:
        logger.exception("agent_chat_send could not queue request %s", dispatch_id)
        return refusal_json(
            f"could not send the request ({type(exc).__name__}); nothing was sent.",
            error_kind="dispatch_queue_failed",
            target_persona=persona_id,
        )

    handle = {
        "ok": True,
        "dispatched": True,
        "dispatch_id": dispatch_id,
        "target_persona": persona_id,
        "session_id": session_id,
        "started_at": started_at,
        "max_seconds": wall_budget,
        "notify_operator": bool(notify_operator),
        "relay_chain": list(chain),
        # Say plainly what happens next. An agent that thinks this call
        # failed to return a reply will re-send; an agent that knows the
        # answer is coming as its own message will move on, which is the
        # entire behaviour change this lane is for.
        "next_expected": (
            "Their reply is NOT in this result — they are working on it now. It will arrive "
            "as a new message in this conversation when they finish and you are idle. Carry "
            "on with something else; do not re-send. If they are still busy with an earlier "
            "turn, this waits for it to end and then runs. Use agent_chat_dispatches to check "
            "whether it is still running, or agent_chat_dispatches(cancel=<dispatch_id>) to "
            "stop work of yours they are still doing."
        ),
    }
    return json.dumps(handle, indent=2, default=str)


def _lane_target(persona_id, sender_session):
    """The target's lane as the sender addresses it, or the tool's own refusal raised."""

    from agent_runtime.running_work.dispatch.agent_chat.threads import resolve_chat_lane_target
    from agent_runtime.running_work.dispatch.owner_route import SendRefused

    target, refusal = resolve_chat_lane_target(persona_id, requested_by_session=sender_session, verb="agent_chat_send")
    if refusal is not None:
        said = json.loads(refusal)
        raise SendRefused(str(said.get("error")), str(said.get("error_kind") or "unsupported_persona"))
    return target


def _send_on_the_owner(dispatch_id, spec, *, sender_session, notify_operator, far, **_queue):
    """The chat it went to (None: a paired install's own); chats run on the session owner."""

    from agent_runtime.running_work.dispatch.owner_route import owner_route

    asked = dict(sender_root=sender_session, message=str(spec["message"]), title=spec["title"], notify_operator=notify_operator)
    if far:
        owner_route().note_far_request(dispatch_id, spec, **asked)
        return None
    return owner_route().send_request(
        dispatch_id, _lane_target(spec["persona_id"], sender_session), session_id=spec["session_id"],
        clarify_token=spec["clarify_token"], new_session=spec["new_session"], max_seconds=spec["max_seconds"], **asked)


def _send_on_the_queue(dispatch_id, spec, *, sender_session, notify_operator, far, chain, parent_turn_id, started_at):
    """The same on the chat send queue."""

    from agent_runtime.running_work.dispatch.agent_chat_dispatch import local

    message, title = spec["message"], spec["title"]
    if far:
        from agent_runtime.running_work.dispatch.agent_chat_dispatch.remote import start_far_request

        start_far_request(dispatch_id, spec, {
            "dispatch_id": dispatch_id, "sender_root": sender_session, "parent_turn_id": parent_turn_id,
            "target_persona": spec["persona_id"], "target_instance_id": "", "title": title or "",
            "ask": str(message)[:4000], "notify_operator": notify_operator, "dispatched_at": started_at,
        }, local.send_reply)
        return None
    target = _lane_target(spec["persona_id"], sender_session)
    root = local.target_root(target, session_id=spec["session_id"], clarify_token=spec["clarify_token"],
                             new_session=spec["new_session"], title=title, message=message, dispatch_id=dispatch_id)
    local.queue_request(dispatch_id=dispatch_id, target=target, root=root, message=message, title=title,
                        max_seconds=spec["max_seconds"], sender_root=sender_session, chain=list(chain),
                        parent_turn_id=parent_turn_id, notify_operator=notify_operator, clarify_token=spec["clarify_token"])
    return root


def agent_chat_dispatches(*, limit=10, state=None, cancel=None, requested_by_session=None):
    """List the caller's requests still waiting or running, or stop one of them (``cancel``).

    A finished request has no record: its answer arrived as its own message in the caller's chat.
    """

    if scope_off():
        return refusal_json(
            "agent_chat is disabled on this runtime (HERMES_AGENT_CHAT_SCOPE=off). "
            "Tell the operator instead of retrying."
        )

    from agent_runtime.running_work.dispatch.agent_chat_dispatch import in_flight_requests, request_of, summarize_for_caller

    scope = str(requested_by_session or "").strip()
    if str(cancel or "").strip():
        return _cancel_own_dispatch(str(cancel).strip(), scope)
    if not scope:
        # Scoped to the caller's own chat root. With no caller identity the
        # honest answer is "I cannot tell which are yours", NOT everyone's.
        return json.dumps(
            {
                "ok": True,
                "count": 0,
                "dispatches": [],
                "next_expected": (
                    "this lane carries no chat session, so there are no dispatches of yours to list"
                ),
            }
        )

    try:
        bounded = max(1, min(int(limit or 10), 100))
    except (TypeError, ValueError):
        bounded = 10
    keep = DISPATCH_FILTERS.get(str(state or "").strip().lower())
    entries = [entry for entry in in_flight_requests() if request_of(entry).get("sender_root") == scope]
    summaries = [summarize_for_caller(entry) for entry in reversed(entries)][:bounded]
    if keep is not None:
        summaries = [row for row in summaries if keep(row)]
    return json.dumps(
        {
            "ok": True,
            "count": len(summaries),
            "running": len(summaries),
            "dispatches": summaries,
            "next_expected": (
                "still waiting or running — their full reply will be delivered to you as a new message "
                "when they finish; nothing to do"
                if summaries
                else "nothing in flight; a finished request's answer is already a message in this chat"
            ),
        },
        indent=2,
        default=str,
    )


#: What the sender is told after its cancel, by ``request_cancel``'s outcome.
_CANCEL_NEXT: Mapping[str, str] = MappingProxyType({
    "stopping": "their turn is being ended now; a short 'cancelled' result arrives as a new message",
    "cancelled": "it had not started; nothing ran, and a short 'cancelled' result arrives as a new message",
    "already_finished": "it had already finished; its result is delivered as usual",
    "not_running": "the paired install had not started it; it will not be sent",
})


def _cancel_own_dispatch(dispatch_id: str, scope: str) -> str:
    """Stop one of the CALLER's requests (RT-A-LEADS-STOP-TO-A-BUSY-HELPER-COMES-BACK-AS-WORK-FAILED).

    The same stop the operator's running-work Stop uses (``agent_chat_dispatch.request_cancel``),
    offered to the agent that sent the work. Scoped to the caller's chat root — another agent's
    request is refused, never stopped.
    """

    from agent_runtime.running_work.dispatch.agent_chat_dispatch import request_cancel
    from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import find_request, request_of
    from agent_runtime.running_work.dispatch.agent_chat_dispatch.remote import far_request

    entry = find_request(dispatch_id) if scope else None
    far = far_request(dispatch_id) if scope else None
    # MUTATION: drop the far half's sender_root check and test_another_senders_cancel_of_a_far_request_is_refused reddens.
    mine = (entry is not None and request_of(entry).get("sender_root") == scope) or (
        far is not None and far["sender_root"] == scope)
    if not mine:
        return refusal_json(
            f"{dispatch_id} is not a request of yours still in flight; nothing was stopped. "
            "List yours with agent_chat_dispatches.",
            error_kind="dispatch_not_yours",
        )
    answer = request_cancel(dispatch_id, reason="sender_cancel")
    outcome = str(answer.get("outcome") or "")
    next_expected = _CANCEL_NEXT.get(outcome)
    if next_expected is None:
        return refusal_json(
            f"{dispatch_id} could not be stopped ({outcome or 'unknown'}). "
            + str(answer.get("detail") or "Tell the operator."),
            error_kind=outcome or "cancel_failed",
        )
    return json.dumps(
        {"ok": True, "dispatch_id": dispatch_id, "outcome": outcome, "next_expected": next_expected},
        indent=2,
        default=str,
    )


#: This tool's ``state`` argument — ITS vocabulary, read by name here and in the schema's enum: a filter over
#: the requests still in flight (``done`` is always empty: a finished request is its reply message).
FILTER_RUNNING = "running"
FILTER_DONE = "done"

#: ``state`` filter -> which summaries it keeps. An unknown or absent filter keeps every one.
DISPATCH_FILTERS: Mapping[str, Callable[[dict], bool]] = MappingProxyType({
    FILTER_RUNNING: lambda row: True,
    FILTER_DONE: lambda row: False,
})
