"""Root goals from the same heads as saved chats. No catalog creation or active workspace fallback."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from typing import Any

from agent_runtime.agents import ExactInstances, PersonaInstanceStore, install_id
from agent_runtime.chats.sessions import chat_heads, chat_session_db
from agent_runtime.chats.sessions.conversation_owner import owner_admits, session_client_scope
from agent_runtime.chats.sessions.episode_marks import mark_lens_episodes
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.store import WorkspaceStore
from agent_runtime.upstream_doors import session_db_read_all
from agent_runtime.vocabulary import Refusal
from agent_runtime.chats.sessions.persona_chat_session import recorded_chat_holder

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


# One join per distinct head. A goal without a listed, stamped root is not a navigation target.
_SQL = """
SELECT s.id, s.model_config, s.archived, s.auto_archived, m.value
FROM state_meta m JOIN sessions s ON s.id=substr(m.key,6)
WHERE m.key GLOB 'goal:*' AND s.source=? AND s.hidden=0
"""


def _mission_rows(db, session):
    if db is None:
        return
    query, args = _SQL, [PERSONA_CHAT_SESSION_SOURCE]
    if session is not None:
        query += " AND m.key=?"
        args.append("goal:" + session)
    rows = [dict(row) for row in session_db_read_all(db, query, args)]
    mark_lens_episodes(db, rows)  # an old owner-less Lens Episode reads operator-only
    yield from rows


def _require_head(db, path):
    if db is None:
        try:
            path.stat()
        except FileNotFoundError:
            return
        raise MissionRefused()


class _Roster:
    """One exact roster and one membership index for the complete set of chat heads."""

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

    def mission(self, row, owner, workspace, local, include_cleared):
        from agent_runtime.chat_turn import chat_goal

        sid = row["id"]
        raw = row["model_config"]
        config = json.loads(raw) if isinstance(raw, str) else raw
        if config and config.get("mission_chat_root_id", sid) != sid:
            return None
        goal = chat_goal.decode_goal(row["value"])
        if goal.status == "cleared" and not include_cleared:
            return None
        holder = (config or {}).get("persona_instance_id")
        if not holder or recorded_chat_holder(sid, config) != holder or not local(holder):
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
        return Root(sid, owner, wid, seat.persona_id, holder, assigned, row["value"], goal, archived)


def roots(scope, *, workspace=None, session=None, include_cleared=False):
    """Return only readable roots. A refused, ambiguous or damaged source cannot certify absence."""
    roster = _Roster()
    found = {}
    with chat_session_db.chat_session_db_read_scope() as process:
        _require_head(process, chat_session_db.chat_session_db_path())
        with chat_heads.holder_read_heads(roster.instances, retired=roster.retired, process_db=process) as heads:
            for db in _readable_heads(process, heads):
                _collect_roots(found, db, process, heads, roster, scope, workspace, session, include_cleared)
    return found


def _readable_heads(process, heads):
    """The process head and each distinct holder head, refusing when any of them cannot be read."""
    unique = {id(head): head for head in heads.values()}
    for head in unique.values():
        if head.scope.refusal:
            raise MissionRefused()
        _require_head(head.db, head.scope.db_path)
    return [process, *(head.db for head in unique.values())]


def _collect_roots(found, db, process, heads, roster, scope, workspace, session, include_cleared):
    """Add *db*'s admitted roots to *found*; a root seen in two heads is refused."""

    def local(holder):
        return (heads[holder].db if holder in heads else process) is db

    for row in _mission_rows(db, session):
        owner = session_client_scope(row)
        if not owner_admits(owner, scope):
            continue
        root = roster.mission(row, owner, workspace, local, include_cleared)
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
