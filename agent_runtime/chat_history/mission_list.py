"""The account's missions as Eternia lists them: each saved chat with a goal, and where it stands."""
from __future__ import annotations

from agent_runtime.chats import current_chat_principal, request_client_scope
from agent_runtime.chat_history.method_params import MISSION_PARAMS
from agent_runtime.chat_history.mission_goals import MissionRefused, Root, installation, roots
from agent_runtime.store import OwnerWork, owner_work

__layer__ = "lanes"

#: The phases, most urgent first.
_ORDER = ("awaiting_input", "failed", "blocked", "in_progress", "unknown", "ready")


def _waiting(sessions, owner_chats):
    from agent_runtime.turn_requests import open_clarify_tickets
    from agent_runtime.chat_settings import pending_session_approvals

    try:
        tickets = open_clarify_tickets(strict=True)  # a silent owner cannot certify no questions
    except (OSError, ValueError):
        raise MissionRefused() from None
    waiting = {sid for sid in sessions if pending_session_approvals(sid)}
    waiting.update(chat.session_id for chat in owner_chats if chat.waiting and chat.session_id in sessions)
    waiting.update(ticket["chat_session_id"] for ticket in tickets if ticket["chat_session_id"] in sessions)
    return waiting


def _phase(goal, *, running, failed, waiting):
    """Judge pauses and current attempts outrank stale activity. A machine wait is never a human ask."""
    paused = goal.status == "paused"
    if goal.status == "done":
        return "ready"
    judge_failed = paused and (goal.consecutive_parse_failures or goal.consecutive_transport_failures)
    barrier = goal.waiting_on_pid or goal.waiting_on_session or goal.waiting_until
    # Resolve current evidence before applying the display order; a resume invalidates the old verdict.
    evidence = (
        ("awaiting_input", waiting),
        ("failed", (failed and not running) or judge_failed),
        ("blocked", paused and goal.last_verdict == "blocked"),
        ("unknown", paused),
        ("in_progress", running),
        ("in_progress", barrier),
    )
    return next((phase for phase, holds in evidence if holds), "unknown")


def _mission_item(root: Root, waiting, running):
    """The mission's row, its urgency and when its goal last moved."""
    # The owner says a turn runs, its record that one failed or was lost.
    # MUTATION: drop ``failed_turn`` and a turn that died with the owner's process reads unknown.
    phase = _phase(root.goal, running=running, failed=root.failed_turn, waiting=waiting)
    target = None
    if phase != "unknown" and not root.archived:
        target = {"persona_instance_id": root.holder, "session_id": root.session}
    item = {"mission_id": root.session, "title": root.goal.goal, "workspace_id": root.workspace, "phase": phase,
            "target": target}
    return _ORDER.index(phase), -max(root.goal.created_at, root.goal.last_turn_at), item


def _mission_collect(install, scope):
    """Recheck the root owner, placement and goal after reading dependent sources."""
    for _ in range(2):
        if installation() != install:
            raise MissionRefused("installation_changed")
        live = roots(scope)
        work = owner_work() if live else OwnerWork()
        if not work.answered:
            raise MissionRefused()  # what runs and what waits is the owner's to say
        waiting = _waiting(live, work.chats) if live else set()
        running = {chat.session_id for chat in work.chats}
        rows = [_mission_item(root, sid in waiting, sid in running) for sid, root in live.items()]
        if install == installation() and live == roots(scope):
            return rows
    raise MissionRefused("mission_snapshot_busy")


def _left_out_unasked():
    """A chat was left out because nobody could say whether the account reaches its agent."""
    asker = current_chat_principal()
    # MUTATION: answer False and test_its_mission_is_told_as_the_chat_is' list says it is whole while nobody answers.
    return bool(asker and asker.agent_reach and asker.agent_reach.unasked)


def list_missions(params):
    limit = params.get("limit", 100)
    if (params.keys() - set(MISSION_PARAMS) or type(limit) is not int or not 1 <= limit <= 100
            or any(not isinstance(params.get(key, "x"), str) for key in ("client_scope", "install_id"))
            or not params.get("install_id")):
        raise MissionRefused("invalid_params", -32602)
    scope = request_client_scope(params)
    try:
        rows = _mission_collect(params["install_id"], scope)
    except MissionRefused:
        raise
    except Exception as exc:
        raise MissionRefused() from exc
    rows.sort(key=lambda row: (*row[:2], row[2]["mission_id"]))
    return {"items": [item for *_, item in rows[:limit]], "complete": not _left_out_unasked()}
