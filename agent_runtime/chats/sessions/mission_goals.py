"""Root goals from the same heads as saved chats. No catalog creation or active workspace fallback."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from typing import Any

from agent_runtime.agents import ExactInstances, PersonaInstanceStore, install_id
from agent_runtime.chats.sessions import chat_heads
from agent_runtime.chats.sessions.chat_record import agent_chat_sql, chat_holder, open_chat_stores
from agent_runtime.chats.sessions.chat_owners import readable_chat_ids
from agent_runtime.chats.sessions.conversation_owner import owner_admits, session_client_scope
from agent_runtime.chats.sessions.episode_marks import mark_lens_episodes
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.session_store_reads import persona_chat_native_tip
from agent_runtime.store import WorkspaceStore
from agent_runtime.upstream_doors import session_db_read_all
from agent_runtime.vocabulary import Refusal

__layer__ = "lanes"


class MissionRefused(Refusal, ValueError):
    data = {"complete": False, "fresh": False}

    def __init__(self, reason="mission_unavailable", code=4090):
        super().__init__(reason)
        self.reason = reason
        self.code = code


@dataclass(frozen=True)
class Root:
    session: str
    owner: str | None
    workspace: str
    persona: str
    holder: str
    members: tuple[str, ...]
    raw: str
    goal: Any
    archived: bool
    failed_turn: bool  # its last turn on the session owner failed or died (:func:`_failed_turn`)


# One join per distinct head. A goal without a listed, stamped root is not a navigation target.
_SQL = f"""
SELECT s.id, s.source, s.parent_session_id, s.chat_id, s.model_config, s.archived, s.auto_archived, m.value
FROM state_meta m JOIN sessions s ON s.id=substr(m.key,6)
WHERE m.key GLOB 'goal:*' AND {agent_chat_sql('s', continuations=True)} AND s.hidden=0
"""


def _mission_rows(db, session):
    query, args = _SQL, []
    if session is not None:
        query += " AND m.key=?"
        args.append("goal:" + session)
    rows = [dict(row) for row in session_db_read_all(db, query, args)]
    mark_lens_episodes(db, rows)  # settles whose a continuation is; an old owner-less Lens Episode reads operator-only
    yield from rows


class _Roster:
    """One exact roster and one membership index for every chat store."""

    def __init__(self):
        scan = PersonaInstanceStore().scan_all()
        self.exact = ExactInstances(scan=scan)
        if scan.unreadable or self.exact.unavailable:
            raise MissionRefused()
        self.instances = scan.instances
        self.retired = chat_heads.RetiredHolders()
        self.workspaces = {}
        self.members = defaultdict(list)
        for instance in self.instances:
            if instance.goal_id:
                self.members[instance.goal_id].append(instance.id)

    def live(self, key):
        canonical, agent = self.exact.resolve(key)
        if key != canonical or agent.id != key:
            raise MissionRefused()
        return agent

    def mission(self, db, row, owner, workspace, include_cleared):
        from agent_runtime.chat_turn import chat_goal

        sid = row["id"]
        raw = row["model_config"]
        config = (json.loads(raw) if isinstance(raw, str) else raw) or {}
        if row["source"] != PERSONA_CHAT_SESSION_SOURCE:
            if chat_holder(row) is None:
                return None
        elif config.get("mission_chat_root_id", sid) != sid:
            return None
        goal = chat_goal.decode_goal(row["value"])
        if goal.status == "cleared" and not include_cleared:
            return None
        holder = config.get("persona_instance_id")
        if not holder or chat_holder(row) != holder:
            raise MissionRefused()
        retired = holder not in self.exact.records
        seat = self.retired.row(holder) if retired else self.live(holder)
        if not seat or seat.id != holder or config.get("persona_id") != seat.persona_id:
            raise MissionRefused()
        wid = seat.workspace_id
        if workspace is not None and wid != workspace:
            return None
        if not wid:
            raise MissionRefused()
        if wid not in self.workspaces:
            self.workspaces[wid] = WorkspaceStore().get(wid)
        place = self.workspaces[wid]
        if place.id != wid:
            raise MissionRefused()
        assigned = tuple(sorted(self.members[sid]))
        for member in assigned:
            self.live(member)
        archived = retired or place.archived or bool(row["archived"] and not row["auto_archived"])
        return Root(sid, owner, wid, seat.persona_id, holder, assigned, row["value"], goal, archived,
                    _failed_turn(db, sid, goal.created_at))


def _failed_turn(db, session_id, since):
    """Whether the chat's last turn failed, or died with the session owner's process, off upstream's own records: a
    failed turn's outcome says so (one from before the goal is not the goal's); a dead one's message waits as
    ``unknown`` until its person decides, and a goal's own follow-up is closed at the restart with a notice."""
    from agent.turn_failure_copy import AUTOMATION_INTERRUPTED_NOTICE

    if session_db_read_all(db, "SELECT 1 FROM session_admissions WHERE target_session_id=? AND status='unknown' LIMIT 1",
                           (session_id,)):
        return True
    # Only a turn that started has a mark: a steer or a cancelled message after the failure is no newer turn.
    last = session_db_read_all(db, "SELECT outcome, transcript_mark FROM session_admissions WHERE target_session_id=? "
                               "AND transcript_mark IS NOT NULL ORDER BY seq DESC LIMIT 1", (session_id,))
    # MUTATION: skip this and a turn that failed while its owner lives reads unknown, which asks nobody to look.
    if last and last[0]["outcome"] == "failed" and session_db_read_all(
            db, "SELECT 1 FROM messages WHERE session_id=? AND id>? AND timestamp>=? LIMIT 1",
            (persona_chat_native_tip(db, session_id), last[0]["transcript_mark"], since)):
        return True
    last = session_db_read_all(db, "SELECT content FROM messages WHERE session_id=? AND active=1 AND role NOT IN "
                               "('session_meta','system') ORDER BY id DESC LIMIT 1",
                               (persona_chat_native_tip(db, session_id),))
    return bool(last) and last[0]["content"] == AUTOMATION_INTERRUPTED_NOTICE


def roots(scope, *, workspace=None, session=None, include_cleared=False):
    """Return only readable roots. A refused, ambiguous or damaged source cannot certify absence."""
    roster = _Roster()
    found = {}
    with open_chat_stores() as stores:
        for _, db in stores:
            if db is None:
                raise MissionRefused()
            _collect_roots(found, db, roster, scope, workspace, session, include_cleared)
    return found


def _collect_roots(found, db, roster, scope, workspace, session, include_cleared):
    """Add *db*'s admitted roots to *found*; a root seen in two stores is refused."""

    for row in _mission_rows(db, session):
        owner = session_client_scope(row)
        if not owner_admits(owner, scope):
            continue
        root = roster.mission(db, row, owner, workspace, include_cleared)
        if root is None:
            continue
        if root.session in found:
            raise MissionRefused()
        found[root.session] = root


def visible_goal_ids(ids, scope):
    """Do not expose private chat IDs on existing agent surfaces once goal_id names a root."""
    wanted = frozenset(value for value in ids if value)
    if scope is None or not wanted:
        return wanted
    try:
        return wanted.intersection(roots(scope))
    except Exception:
        return frozenset()


def mission_as_read_by(seat, scope):
    """The agent's ``goal_id`` and ``current_chat_goal`` as the account *scope* reads them: the text is its loaded
    chat's, told only to an account that may read that chat."""
    chat = seat.default_chat_session_id if seat else None
    told = seat and (not chat or readable_chat_ids([chat], client_scope=scope))
    return {"goal_id": next(iter(visible_goal_ids([seat.goal_id], scope)), None) if seat else None,
            "current_chat_goal": seat.current_chat_goal if told else None}


def require_mission_goal(goal_id, scope, *, previous=None):
    """Identity admission, at preview and again inside the edit. Empty string explicitly unlinks."""
    if goal_id != goal_id.strip():
        raise MissionRefused("invalid_goal_id", -32602)
    try:
        # Replacing a private link also removes a member from its current root.
        if scope and previous and previous != goal_id:
            old = roots(None, session=previous).get(previous)
            if old and not owner_admits(old.owner, scope):
                raise MissionRefused("goal_not_found", 4001)
        if goal_id and goal_id not in roots(scope, session=goal_id):
            raise MissionRefused("goal_not_found", 4001)
    except MissionRefused:
        raise
    except Exception as exc:
        raise MissionRefused() from exc


def installation():
    current = install_id()
    if not current:
        raise MissionRefused()
    return current
