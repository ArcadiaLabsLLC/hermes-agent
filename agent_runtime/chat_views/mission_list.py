"""One live projection for the mission deck, attention list, exact navigation and list notices."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import secrets
import threading
import time

from agent_runtime.chats import request_client_scope
from agent_runtime.chats import MissionRefused, Root, installation, roots
from agent_runtime.install_roots import session_owner_chats
from agent_runtime.store import OwnerWork, owner_work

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


def _waiting(sessions, owner_chats):
    from agent_runtime.chat_turn import open_clarify_tickets
    from agent_runtime.chats import pending_session_approvals

    try:
        tickets = open_clarify_tickets(strict=True)  # an unreadable journal cannot certify no questions
    except (OSError, ValueError):
        raise MissionRefused() from None
    waiting = {sid for sid in sessions if pending_session_approvals(sid)}
    waiting.update(chat.session_id for chat in owner_chats if chat.waiting and chat.session_id in sessions)
    waiting.update(ticket["chat_session_id"] for ticket in tickets if ticket["chat_session_id"] in sessions)
    return waiting


def _phase(goal, work, waiting):
    """Judge pauses and current attempts outrank stale activity. A machine wait is never a human ask."""
    paused = goal.status == "paused"
    if goal.status == "done":
        return "ready"
    judge_failed = paused and (goal.consecutive_parse_failures or goal.consecutive_transport_failures)
    barrier = goal.waiting_on_pid or goal.waiting_on_session or goal.waiting_until
    # Resolve current evidence before applying the display order. Uncertain outcomes veto
    # a worker that still claims to be running, and a resume invalidates the old verdict.
    evidence = (
        ("awaiting_input", waiting),
        ("failed", work == "failed" or judge_failed),
        ("blocked", paused and goal.last_verdict == "blocked"),
        ("unknown", paused or work in {"unknown", "stopped", "lost"}),
        ("in_progress", work == "running"),
        ("in_progress", barrier),
    )
    return next((phase for phase, holds in evidence if holds), "unknown")


def _mission_item(root: Root, install, scope, waiting, running):
    from agent_runtime.running_work import root_work

    stamp, work = root_work(root.session, root.goal.created_at)
    # A turn on the session owner is in no journal of ours: the owner says it runs, its record that it failed or was lost.
    # MUTATION: drop ``failed_turn`` and a turn that died with the owner's process reads unknown.
    phase = _phase(root.goal, "running" if running else "failed" if root.failed_turn else work, waiting)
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
        work = owner_work() if live else OwnerWork()
        if not work.answered and session_owner_chats():
            raise MissionRefused()  # what runs and what waits is the owner's to say
        owner_chats = work.chats
        waiting = _waiting(live, owner_chats) if live else set()
        running = {chat.session_id for chat in owner_chats}
        rows = [_mission_item(root, current, scope, sid in waiting, sid in running) for sid, root in live.items()]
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
