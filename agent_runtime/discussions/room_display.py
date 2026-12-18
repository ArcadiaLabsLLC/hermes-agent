"""Resolve the words and state codes every discussion surface reads."""
from __future__ import annotations

__layer__ = "lanes"

_MEMBER_LABELS = {
    "ready": "Ready", "finished": "Finished", "queued": "Waiting for a turn",
    "working": "Responding", "listening": "Waiting for another participant",
    "waiting_input": "Needs your input", "uncertain": "Result uncertain",
    "stopping": "Waiting for Stop confirmation", "joining": "Joining",
    "removing": "Leaving after work stops", "removed": "Left · history retained",
    "failed": "Could not answer", "unknown": "Status unknown",
}
_PHASE_LABELS = {
    "initializing": "Starting", "open": "Ready", "stopping": "Waiting for Stop confirmation",
    "paused": "Stopped", "ending": "Ending", "ended": "Ended", "failed": "Needs attention",
}
_PROGRESS_LABELS = {
    "starting": "Preparing the discussion", "queued": "Waiting to start", "working": "Discussing",
    "waiting_input": "Needs your input", "uncertain": "Checking the last turn",
    "stopping": "Waiting for Stop confirmation", "stopped": "Discussion stopped",
    "ending": "Ending the discussion", "ended": "Discussion ended", "failed": "Discussion needs attention",
    "finished": "Discussion finished", "ready": "Ready for a topic",
}
_NAMED_ACTIVITY = {"queued": "waiting to start", "working": "working", "waiting_input": "needs your input"}
_PHASE_ACTIVITY = {
    "initializing": "starting", "paused": "stopped", "stopping": "stopping",
    "ending": "ending", "ended": "ended", "failed": "failed",
}
_PROGRESS_DETAILS = {
    "uncertain": "The outcome is not confirmed. Review the pending turn before continuing.",
    "stopping": "Waiting for the current work to acknowledge Stop.",
    "ending": "Waiting for the current work to acknowledge Stop.",
    "stopped": "Stopped at your request. The conversation is saved.",
    "ended": "Ended at your request. The conversation is saved.",
}
_COMPLETION_DETAILS = {
    "conclusion_completed": "The moderator’s conclusion is ready. Review its findings and open questions.",
    "conclusion_empty": "The moderator did not provide a conclusion. The earlier contributions are saved.",
    "conclusion_failed": "The conclusion could not finish. The earlier contributions are saved.",
    "conclusion_cancelled": "The conclusion was stopped. The earlier contributions are saved.",
    "conclusion_deferred": "The conclusion needs attention. Review the pending turn.",
    "conclusion_member_unavailable": "The moderator is no longer participating. No conclusion was scheduled.",
    "max_rounds": "The selected round limit was reached. Send a message to continue.",
    "max_messages": "The contribution limit was reached. Send a message to continue.",
    "silent_round": "No further contributions were scheduled. Send a message to continue.",
    "comparison_finished": "Answers are ready. Discuss them together or ask a follow-up.",
    "reply_finished": "Reply finished. Continue with the group whenever you like.",
}
_LIVE = ("waiting_input", "uncertain", "stopping", "working", "queued")
_PRESENT = {"active", "joining", "removing"}


def completion_detail(reason: str | None) -> str:
    """The display words for a completed topic, live or in its event history."""
    return _COMPLETION_DETAILS.get(reason, "Replies finished. Send a message to continue.")


def task_display(task, phase):
    status = task["status"]
    if task["question"] is not None:
        code = "waiting_input"
    elif status == "indeterminate" or task["attempt_stage"] == "uncertain" or status == "deferred":
        code = "uncertain"
    elif status == "stopping":
        code = "stopping"
    else:
        code = {"queued": "queued", "running": "working", "settled": "finished",
                "failed": "failed", "cancelled": "finished"}.get(status, "unknown")
    if phase in {"stopping", "ending"} and code in _LIVE:
        code = "stopping"
    return {"code": code, "label": _MEMBER_LABELS[code], "pending": code in _LIVE}


def _detail(activity, reason, waiting, failed):
    if activity in _PROGRESS_DETAILS:
        return _PROGRESS_DETAILS[activity]
    if activity == "finished":
        return completion_detail(reason)
    if activity == "failed":
        return (f"{failed} could not answer. Other replies are kept." if failed
                else "Review the room details. The conversation has not been removed.")
    return f"Waiting · {waiting}" if waiting else "Public contributions appear when each turn finishes."


def room_display(run, members, tasks, history, *, round_limit, moderator):
    """Use log evidence independent of the transcript page returned to the caller."""
    phase = run["phase"]
    failed = set(history.get("failed_member_ids", ()))
    live = [task for task in tasks if task["display"]["pending"]
            and (task["source_event_seq"] or 0) >= history.get("topic_seq", 0)]
    states = {}
    for task in live:
        states.setdefault(task["member_id"], set()).add(task["display"]["code"])
    working = any("working" in codes for codes in states.values())
    activity = _PHASE_ACTIVITY.get(phase)
    if activity is None:
        codes = {code for member_codes in states.values() for code in member_codes}
        activity = next((code for code in ("uncertain", "waiting_input", "stopping", "working", "queued")
                         if code in codes), None)
        activity = activity or ("failed" if failed else "finished" if history.get("finished") else "ready")

    projected = []
    for member in members:
        mid, status = member["member_id"], member["status"]
        code = next((code for code in _LIVE if code in states.get(mid, ())), None)
        if status == "removed":
            code = "removed"
        elif phase in {"stopping", "ending"} and status in _PRESENT:
            code = "stopping"
        elif code is None:
            if mid in failed:
                code = "failed"
            elif status == "active":
                code = "finished" if phase in {"ended", "failed"} else "listening" if working else "ready"
            else:
                code = status if status in _PRESENT else "unknown"
        identity = {key: member[key] for key in ("install_id", "instance_id")}
        role = "moderator" if identity == moderator else "participant"
        projected.append({**member, "role": role, "display": {"code": code, "label": _MEMBER_LABELS[code]}})

    active = [m for m in members if m["member_id"] in states]
    waiting = [m for m in members if m["status"] in _PRESENT and m["member_id"] not in states]
    failed_members = [m for m in members if m["member_id"] in failed]
    names = ", ".join(m["display_name"] for m in active)
    label = f"{names} · {_NAMED_ACTIVITY[activity]}" if names and activity in _NAMED_ACTIVITY else _PROGRESS_LABELS[activity]
    round_index = next((task["round_index"] for task in live if task["round_index"] is not None),
                       history.get("round_index"))
    return projected, {
        "code": activity, "label": label, "phase_label": _PHASE_LABELS.get(phase, "Status unknown"),
        "detail": _detail(activity, history.get("reason"), ", ".join(m["display_name"] for m in waiting),
                          ", ".join(m["display_name"] for m in failed_members)),
        "working_member_ids": [m["member_id"] for m in active
                               if "working" in states[m["member_id"]]],
        "active_member_ids": [m["member_id"] for m in active],
        "waiting_member_ids": [m["member_id"] for m in waiting],
        "failed_member_ids": [m["member_id"] for m in failed_members],
        "round": None if round_index is None else round_index + 1,
        "round_limit": round_limit,
    }
