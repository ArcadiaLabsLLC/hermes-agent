"""Delivery repair verbs: dispatch redeliver, turn resolve, audit.

Separate because these act on a turn after the fact, never start one.
"""

from __future__ import annotations

from agent_runtime.vocabulary import emit_json
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.install_roots import attach_root_observability

__layer__ = "lanes"
__all__ = [
    "_cmd_mission_chat_audit",
    "_cmd_mission_chat_dispatch_redeliver",
    "_cmd_mission_chat_turn_resolve",
]


#: What the redeliver verb tells the operator to do about each refusal. Beside
#: the outcomes rather than inside the handler so a new outcome cannot ship
#: without an answer to "so what do I do".
_DISPATCH_REDELIVER_NEXT_EXPECTED = {
    "not_found": "check the dispatch id; only rows still inside the store's retention window exist",
    "already_delivered": "nothing to do — the sender already received this reply",
    "not_dropped": "the dispatch is still running; its reply is delivered when it finishes",
}


def _cmd_mission_chat_dispatch_redeliver(args) -> int:
    """Re-queue one settled dispatch reply's delivery in its chat's send queue.

    The operator's way back from a terminal give-up. A dropped row still holds a
    real answer that its sender was never told — the 2026-08-24
    ``foreign_chat_session`` outage produced a queue full of exactly these — and
    once the reason the delivery was refused is fixed and a serve restart has
    picked the fix up, the row deserves another pass rather than a hand-written
    re-send that loses the dispatch's provenance.

    A PENDING row answers ``requeued``: its send is put back in the queue (it
    converges on one already there), which is how a row armed before deliveries
    rode the queue gets delivered. Refusals are TYPED, not silent: re-arming a
    delivered row would deliver a second copy, and a running dispatch has
    nothing to deliver yet.

    Never prints message bodies. The ask and the reply live on the row, the row
    is a queue record and not a transcript, and an operator repairing a delivery
    queue does not need to read either — the thread this re-arms into is where
    the text belongs.
    """

    # Function-local, like the rest of this file. Neither vocabulary is
    # re-spelled — the admission kind is the enum member, and the queue's own
    # refusals are read off ``dispatch_store``, which owns them.
    from agent_runtime.running_work import dispatch_store
    from agent_runtime.chat_turn import ChatErrorKind

    dispatch_id = safe_assignment_text(getattr(args, "dispatch_id", None), limit=200)
    if not dispatch_id:
        data = attach_root_observability(
            {
                "ok": False,
                "capability_id": "mission.chat.dispatch.redeliver",
                "error_kind": ChatErrorKind.INVALID_REQUEST,
                "error": "dispatch_id is required",
            }
        )
        print(emit_json(data) if args.json else data["error"])
        return 2

    try:
        outcome, row = dispatch_store.rearm_delivery(dispatch_id)
    except Exception as exc:
        data = attach_root_observability(
            {
                "ok": False,
                "capability_id": "mission.chat.dispatch.redeliver",
                "error_kind": dispatch_store.ERROR_KIND_DISPATCH_STORE_UNAVAILABLE,
                "error": safe_assignment_text(str(exc), limit=320),
                "dispatch_id": dispatch_id,
            }
        )
        print(emit_json(data) if args.json else data["error"])
        return 2

    record = row if isinstance(row, dict) else {}
    # The queue-record fields ONLY. `ask` / `reply` are deliberately absent.
    state = {
        "dispatch_id": dispatch_id,
        "state": record.get("state") or "",
        "delivery_state": record.get("delivery_state") or "",
        "delivery_attempts": int(record.get("delivery_attempts") or 0),
        "delivery_error": record.get("delivery_error") or None,
        "target_persona": record.get("target_persona") or "",
        "target_instance_id": record.get("target_instance_id") or "",
        "sender_session_id": record.get("sender_session_id") or "",
    }
    if outcome not in (dispatch_store.REARM_REARMED, dispatch_store.REARM_REQUEUED):
        data = attach_root_observability(
            {
                "ok": False,
                "capability_id": "mission.chat.dispatch.redeliver",
                "error_kind": dispatch_store.REARM_ERROR_KINDS.get(
                    outcome, dispatch_store.ERROR_KIND_DISPATCH_STORE_UNAVAILABLE
                ),
                "error": f"dispatch delivery cannot be re-armed: {outcome}",
                "outcome": outcome,
                **state,
                "next_expected": _DISPATCH_REDELIVER_NEXT_EXPECTED.get(
                    outcome, "inspect the dispatch row before re-arming it"
                ),
            }
        )
        print(emit_json(data) if args.json else data["error"])
        return 2

    data = attach_root_observability(
        {
            "ok": True,
            "capability_id": "mission.chat.dispatch.redeliver",
            "outcome": outcome,
            **state,
            "next_expected": (
                "the serve runs it in the chat's send queue once the chat is idle; a serve "
                "process without the fix that dropped it will drop it again"
            ),
        }
    )
    print(
        emit_json(data)
        if args.json
        else (
            f"{outcome} {dispatch_id}: delivery_state="
            f"{state['delivery_state']} attempts={state['delivery_attempts']}"
        )
    )
    return 0


def _cmd_mission_chat_turn_resolve(args) -> int:
    """The argv door; the decision is ``agent_runtime.chats.live_log.chat_verbs.turn_resolve``."""
    from agent_runtime.chats import resolve_chat_turn

    data = resolve_chat_turn(
        session_id=getattr(args, "session_id", None),
        client_message_id=getattr(args, "client_message_id", None),
        **({"turn_id": args.turn_id} if getattr(args, "turn_id", None) is not None else {}),
        action=getattr(args, "action", None),
        persona_instance_id=getattr(args, "persona_instance_id", None),
        reason=getattr(args, "reason", None),
    )
    if "resolution" not in data:
        print(emit_json(data) if args.json else data["error"])
        return 2
    print(emit_json(data) if args.json else data["next_expected"])
    return 0 if data["ok"] else 2


def _cmd_mission_chat_audit(args) -> int:
    """The argv door; the read is ``agent_runtime.chats.live_log.chat_verbs.turn_audit``."""
    from agent_runtime.chats import turn_audit

    data = turn_audit(
        persona_instance_id=getattr(args, "persona_instance_id", None),
        session_id=getattr(args, "session_id", None),
        turn_id=getattr(args, "turn_id", None),
        limit=getattr(args, "limit", None),
    )
    if not data["ok"]:
        print(emit_json(data) if args.json else data["error"])
        return 2
    if args.json:
        print(emit_json(data))
        return 0
    ns = data["namespace"]
    print(f"namespace {ns['kind']} {ns['id']} on {ns['machine']['install_id'] or ns['machine']['state']}"
          f" ({ns['store_root']}) — {data['count']} of {data['total']} turn(s)")
    for turn in data["turns"]:
        usage = turn["usage"] or {}
        print(f"{turn['started_at'] or '?'} {turn['turn_id']} {turn['state']} "
              f"wall={turn['wall_seconds']}s tools={len(turn['tool_calls'])} "
              f"model={usage.get('model') or '?'} in={usage.get('input_tokens')} out={usage.get('output_tokens')}")
        for call in turn["tool_calls"]:
            flag = " TIMED OUT" if call["timed_out"] else ""
            print(f"  {call['name']} exit={call['exit_code']} {call['duration_ms']}ms{flag} {call['command'] or call['args'] or ''}"[:240])
        for key in ("files_written", "worktrees", "branches", "commits"):
            for row in turn[key]:
                print(f"  {key}: {row}"[:240])
    return 0
