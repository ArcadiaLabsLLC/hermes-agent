"""One live projection for the mission deck, attention list, exact navigation and list notices."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import secrets
import threading
import time

from agent_runtime.chats.sessions.conversation_owner import request_client_scope
from agent_runtime.chats.sessions.mission_goals import MissionRefused, Root, installation, roots
from agent_runtime.chats.sessions.persona_chat_continuity.clarify_tickets import (
    CLARIFY_TICKET_OPEN, PersonaChatClarifyTicketStore,
)
from agent_runtime.vocabulary import ACTIVE_LANE_STATES, WorkerSessionState as State

__layer__ = "lanes"

MISSION_PARAMS = ("client_scope", "cursor", "expected_item_revision", "install_id", "limit",
                  "mission_id", "mode", "workspace_id")
_ORDER = ("awaiting_input", "failed", "blocked", "in_progress", "finalizing", "unknown", "ready")
_ATTENTION = frozenset(_ORDER[:3])
_KEY = secrets.token_bytes(32)
_LOCK = threading.Lock()
_revision = 0


def _next_revision():
    """Reserve BEFORE any reads. A slower earlier collection cannot get a later number at completion."""
    global _revision
    with _LOCK:
        _revision = max(_revision + 1, time.time_ns() // 1000)
        return _revision


def _digest(*parts):
    encoded = json.dumps(parts, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(_KEY, encoded, hashlib.sha256).hexdigest()


def _waiting(sessions):
    from agent_runtime.chat_turn import clarify_question_moved_past
    from agent_runtime.chats.sessions.session_controls import pending_session_approvals

    tickets, unreadable = PersonaChatClarifyTicketStore().scan_records()
    if unreadable:
        raise MissionRefused()
    waiting = {sid for sid in sessions if pending_session_approvals(sid)}
    for ticket in tickets:
        sid = ticket.get("chat_session_id")
        if sid in sessions and ticket.get("state") == CLARIFY_TICKET_OPEN and not clarify_question_moved_past(ticket):
            waiting.add(sid)
    return waiting


def _phase(goal, work, states, waiting):
    """Judge pauses and current attempts outrank stale activity. A machine wait is never a human ask."""
    paused = goal.status == "paused"
    if goal.status == "done":
        return "finalizing" if work == "finalizing" else "ready"
    judge_failed = paused and (goal.consecutive_parse_failures or goal.consecutive_transport_failures)
    barrier = goal.waiting_on_pid or goal.waiting_on_session or goal.waiting_until
    active = states & (ACTIVE_LANE_STATES - {State.WAITING_ON_PROOF})
    # Resolve current evidence before applying the display order. Uncertain outcomes veto
    # a worker that still claims to be running, and a resume invalidates the old verdict.
    evidence = (
        ("awaiting_input", waiting or State.WAITING_ON_HUMAN in states),
        ("failed", work == "failed" or judge_failed),
        ("blocked", State.BLOCKED in states or (paused and goal.last_verdict == "blocked")),
        ("unknown", paused or work in {"unknown", "stopped", "lost"}),
        ("in_progress", work == "running" or active),
        ("finalizing", work == "finalizing" or State.WAITING_ON_PROOF in states),
        ("in_progress", barrier),
    )
    return next((phase for phase, holds in evidence if holds), "unknown")


def _mission_item(root: Root, install, scope, waiting):
    from agent_runtime.running_work import root_work

    stamp, work = root_work(root.session, root.goal.created_at)
    phase = _phase(root.goal, work, {state for _, state in root.members}, waiting)
    destination = {"install_id": install, "workspace_id": root.workspace}
    target = None
    if phase != "unknown" and not root.archived:
        target = {**destination, "persona_id": root.persona, "persona_instance_id": root.holder,
                  "session_id": root.session}
    item = {**destination, "mission_id": root.session, "title": root.goal.goal,
            "agent_count": len(root.members), "phase": phase, "urgency": _ORDER.index(phase),
            "needs_attention": None if phase == "unknown" else phase in _ATTENTION,
            "next_action": "open_console" if target else "none", "target": target}
    activity = max(stamp, root.goal.last_turn_at)
    item["item_revision"] = _digest("item", scope, root.owner, root.members, root.raw, item, activity)
    return activity, item


def _mission_collect(scope, workspace=None, session=None, *, watching=False):
    """Recheck the root owner, placement, membership and goal after reading dependent sources."""
    current = installation()
    for _ in range(2):
        before = roots(scope, workspace=workspace, session=session, include_cleared=watching)
        live = {sid: root for sid, root in before.items() if root.goal.status != "cleared"}
        waiting = _waiting(live) if live else set()
        rows = [_mission_item(root, current, scope, sid in waiting) for sid, root in live.items()]
        if current == installation() and before == roots(
                scope, workspace=workspace, session=session, include_cleared=watching):
            return current, before, rows
    raise MissionRefused("mission_snapshot_busy")


def mission_changes(previous):
    """The socket follower keeps only digests. A clear uses the root's CURRENT audience."""
    current, records, rows = _mission_collect(None, watching=True)
    latest = {row["mission_id"]: row["item_revision"] for _, row in rows}
    changes = []
    for sid in latest.keys() | previous.keys():
        if latest.get(sid) != previous.get(sid) and sid in records:
            root = records[sid]
            changes.append((root.owner, {"install_id": current, "workspace_id": root.workspace}))
    return latest, changes


def _mission_summary(rows):
    items = [item for _, item in rows]
    attention = sum(item["needs_attention"] is True for item in items)
    active = sum(item["phase"] in {"in_progress", "finalizing"} for item in items)
    unknown = sum(item["phase"] == "unknown" for item in items)
    pulse = next(name for count, name in ((attention, "attention"), (active, "active"), (unknown, "unknown"),
                                          (len(items), "ready"), (1, "empty")) if count)
    return {"mission_count": len(items), "agent_count": sum(item["agent_count"] for item in items),
            "attention_count": attention, "active_count": active, "unknown_count": unknown, "pulse": pulse}


def _mission_query(params):
    mode = params.get("mode", "operational")
    exact = mode == "exact"
    limit = 1 if exact else params.get("limit", 5)
    required = {"install_id"} | ({"workspace_id", "mission_id"} if exact else set())
    forbidden = {"limit", "cursor"} if exact else {"mission_id", "expected_item_revision"}
    strings = [v for key, v in params.items() if key != "limit"]
    if (not required <= params.keys() or forbidden.intersection(params) or params.keys() - set(MISSION_PARAMS)
            or any(not isinstance(v, str) or not v or v.strip() != v or len(v) > 256 for v in strings)
            or mode not in {"operational", "attention", "exact"} or type(limit) is not int or not 1 <= limit <= 100):
        raise MissionRefused("invalid_params", -32602)
    query = {"install_id": params["install_id"], "workspace_id": params.get("workspace_id"),
             "mode": mode, "limit": limit}
    if exact:
        query["mission_id"] = params["mission_id"]
    return query


def _mission_page(rows, query, params, scope):
    recent = query["workspace_id"] is None and "limit" not in params
    rows.sort(key=lambda pair: (-pair[0], pair[1]["mission_id"]))
    if not recent:
        rows.sort(key=lambda pair: pair[1]["urgency"])
    generation = _digest("page", scope, query, recent, [item["item_revision"] for _, item in rows])
    start = 0
    if "cursor" in params:
        offset, _, token = params["cursor"].partition(".")
        if not offset.isascii() or not offset.isdecimal() or not 0 < int(offset) < len(rows) or not (
                token.isascii() and hmac.compare_digest(token, _digest(generation, offset))):
            raise MissionRefused("stale_cursor")
        start = int(offset)
    end = start + query["limit"]
    page = [item for _, item in rows[start:end]]
    page.sort(key=lambda item: item["urgency"])
    cursor = None if end >= len(rows) else f"{end}.{_digest(generation, str(end))}"
    return page, cursor


def list_missions(params):
    revision = _next_revision()
    query = _mission_query(params)
    scope = request_client_scope(params)
    try:
        if installation() != query["install_id"]:
            raise MissionRefused("installation_changed")
        current, _, rows = _mission_collect(scope, query["workspace_id"], query.get("mission_id"))
        if current != query["install_id"]:
            raise MissionRefused("installation_changed")
        if query["mode"] == "attention":
            rows = [pair for pair in rows if pair[1]["needs_attention"]]
        if query["mode"] == "exact":
            if not rows:
                raise MissionRefused("mission_not_found", 4001)
            if "expected_item_revision" in params and params["expected_item_revision"] != rows[0][1]["item_revision"]:
                raise MissionRefused("stale_item")
        items, cursor = _mission_page(rows, query, params, scope)
        return {"scope": query, "revision": revision, "complete": cursor is None, "fresh": True,
                "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "next_cursor": cursor, "summary": _mission_summary(rows), "items": items}
    except MissionRefused:
        raise
    except Exception as exc:
        raise MissionRefused() from exc
