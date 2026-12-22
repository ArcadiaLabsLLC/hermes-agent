"""Plain reads of what the chat stores record, for the code below the chat features.

Owner ruling 2026-12-21 (row ``RT-PKG-THE-AGENTS-CUTS-WHOSE-HAND-IN-RUNS-UP-TO-THE-RPC-GET-ONE-CARRIER``): the
agents feature asks these facts without importing chats, chat-turn or discussions. Each is a direct, read-only
read of one record on disk; none takes a lock or writes:

- the turn journal (``<store root>/mission_chat_turns/*.json``, one map of turn records per session): the newest
  turn start per instance and the instances with a turn in flight;
- the chat stores of the session owner (each profile's ``state.db``): the newest turn start of its chats;
- the busy-root send queue (``<store root>/chat_root_send_queue/<root>/*.json``): whether a send waits on a root;
- the accept receipts (``<store root>/chat_turn_reservations/*.json``): the instances a first send has chosen;
- the discussion run tables in the head home's ``state.db``: the instances seated in a running room.

The on-disk names are owned here; chat-turn's writers import them.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from agent_runtime import install_roots
from agent_runtime.vocabulary import iso_timestamp, process_proven_gone, read_versioned_receipt, safe_assignment_text

__layer__ = "models"

__all__ = [
    "CHAT_ROOT_SEND_QUEUE_DIRNAME",
    "CHAT_TURN_RESERVATIONS_DIRNAME",
    "MISSION_CHAT_STEER_DIRNAME",
    "RUNNING_ROOM_PHASE",
    "TURN_JOURNAL_DIRNAME",
    "instances_in_turn",
    "last_turn_started_by_instance",
    "read_turn_journal",
    "running_room_seats",
    "send_queue_has_entries",
    "start_claimed_instances",
    "turn_journal_files",
]

TURN_JOURNAL_DIRNAME = "mission_chat_turns"
CHAT_ROOT_SEND_QUEUE_DIRNAME = "chat_root_send_queue"
#: The words added to a running turn that its engine had taken and not yet given to the model.
MISSION_CHAT_STEER_DIRNAME = "mission_chat_steer"
#: The chat lane's ACCEPT receipts. Named so the core cache's exclusion sets import them
#: (RT-CORE-CACHE-INPUT-FAMILIES): rewritten on every turn and read by no projection section.
CHAT_TURN_RESERVATIONS_DIRNAME = "chat_turn_reservations"

#: The ended words a turn record stores (chat-turn's ``TERMINAL_TURN_STATES``); a record with none is unsettled.
_ENDED = frozenset({"projected", "budget_exhausted", "provider_refused", "interrupted"})
#: An accept receipt's envelope and the states that still claim the instance a first send chose.
_RECEIPT_SCHEMA_VERSION = 1
_RECEIPT_STATES = frozenset({"accepted", "settled", "allocating"})
_CLAIMING = frozenset({"accepted", "allocating"})
#: A run still holds its members until it ends or fails (discussions' ``owned`` shares it).
RUNNING_ROOM_PHASE = "phase NOT IN ('ended','failed')"
_SEATED = ("SELECT DISTINCT m.instance_id FROM mc_discussion_members m JOIN mc_discussion_runs r ON r.run_id=m.run_id"
           " WHERE r." + RUNNING_ROOM_PHASE + " AND m.status!='removed' AND m.install_id=? AND m.instance_id IS NOT NULL")

_AGENT = "CASE WHEN json_valid({0}.model_config) THEN json_extract({0}.model_config,'$.persona_instance_id') END"
_LAST_TURNS = (
    f"SELECT COALESCE({_AGENT.format('s')},{_AGENT.format('p')}) agent, MAX((SELECT m.timestamp FROM messages m WHERE "
    "m.session_id=a.target_session_id AND m.id>a.transcript_mark ORDER BY m.id LIMIT 1)) "
    "FROM (SELECT target_session_id, MAX(seq) last FROM session_admissions WHERE transcript_mark IS NOT NULL "
    "GROUP BY target_session_id) t JOIN session_admissions a ON a.seq=t.last JOIN sessions s ON s.id=a.target_session_id "
    "LEFT JOIN sessions p ON p.id=s.parent_session_id GROUP BY agent")


def turn_journal_files() -> list[Path]:
    """Every session's turn journal file, sorted; none when the journal folder cannot be read."""

    try:
        return sorted(p for p in (install_roots.store_root() / TURN_JOURNAL_DIRNAME).glob("*.json") if p.is_file())
    except OSError:
        return []


def read_turn_journal(path: Path, *, strict: bool = False) -> dict[str, Any]:
    """One session's journal map; a missing file is empty, a torn one empty unless ``strict``."""

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        if strict:
            raise
        return {}
    if strict and not isinstance(data, dict):
        raise ValueError("invalid session journal")
    return data if isinstance(data, dict) else {}


def _turn_records():
    for path in turn_journal_files():
        for record in read_turn_journal(path).values():
            if isinstance(record, dict):
                yield record


def last_turn_started_by_instance() -> dict[str, str]:
    """The newest turn start per persona instance, ``{instance_id: started_at}`` (the directory's ``last_used_at``).

    RT-AGENT-INSTANCE-SAYS-WHEN-IT-WAS-LAST-USED: the journal is the one record of a chat turn on an instance, so
    "last used" is derived here, never stored twice. A chat on the session owner has its turns in its own store, read beside it. A turn counts from its admission (``started_at``, else
    ``updated_at``), whatever state it reached; the journal's stamps order lexically.
    """

    newest: dict[str, str] = {}
    for record in _turn_records():
        instance_id = safe_assignment_text(record.get("persona_instance_id"), limit=200)
        stamp = safe_assignment_text(record.get("started_at") or record.get("updated_at"), limit=80)
        if instance_id and stamp and stamp > newest.get(instance_id, ""):
            newest[instance_id] = stamp
    # MUTATION: read the journal alone and an agent's last use stops at its last turn of the old engine.
    for instance_id, stamp in _owner_turn_starts():
        if stamp > newest.get(instance_id, ""):
            newest[instance_id] = stamp
    return newest


def _owner_turn_starts():
    """``(instance id, started_at)`` of the newest turn of each agent's chats on the session owner, from the row that
    turn wrote first. A chat branched from another carries no agent of its own: its parent's. A store that does not
    read says nothing."""

    from agent_runtime.store.session_owner import owner_homes
    from sqlite_support import read_only_db_uri

    for home in owner_homes():
        try:
            with closing(sqlite3.connect(read_only_db_uri(home / "state.db"), uri=True, timeout=1.0)) as conn:
                rows = conn.execute(_LAST_TURNS).fetchall()
        except (OSError, sqlite3.Error):
            continue
        for instance_id, started in rows:
            if instance_id and (stamp := iso_timestamp(started)):
                yield safe_assignment_text(instance_id, limit=200), stamp


def instances_in_turn() -> frozenset[str]:
    """The agents with a chat turn in flight now: one journal walk, whatever the number of agents. A chat's
    newest record with no ended word is its running turn (a dead one counts until the chat's next turn). None once
    chats run on the session owner (``session_owner.owner_work``): no later turn would end a dead one there."""

    if install_roots.session_owner_chats():
        return frozenset()
    instances = set()
    for path in turn_journal_files():
        records = [record for record in read_turn_journal(path).values() if isinstance(record, dict)]
        newest = max(records, key=lambda record: str(record.get("started_at") or record.get("updated_at") or ""),
                     default=None)
        if newest is not None and newest.get("state") not in _ENDED:
            instances.add(safe_assignment_text(newest.get("persona_instance_id"), limit=200))
    return frozenset(instances) - {""}


def send_queue_has_entries(root_session_id: str) -> bool:
    """Whether any send is waiting for (or running on) this chat root. Never once chats run on the session owner: what
    waited then is shown to the person (``chats.sessions.waited_messages``), and nothing runs it."""

    if install_roots.session_owner_chats():
        return False
    root = str(root_session_id or "").strip()
    directory = install_roots.store_root() / CHAT_ROOT_SEND_QUEUE_DIRNAME / install_roots.safe_path_token(root)
    return directory.is_dir() and any(directory.glob("*.json"))


def start_claimed_instances() -> frozenset[str]:
    """The instances a first send has chosen and not yet finished with: a start receipt still ``allocating``, or
    ``accepted`` and not settled. The staffing rule reads these as busy, so two competing sends never both reuse
    one instance before its worker takes the chat's lease. An unreadable receipt claims nothing, and none does once
    chats run on the session owner."""

    if install_roots.session_owner_chats():
        return frozenset()
    claimed: set[str] = set()
    for path in (install_roots.store_root() / CHAT_TURN_RESERVATIONS_DIRNAME).glob("*.json"):
        try:
            raw, state = read_versioned_receipt(
                path, schema_version=_RECEIPT_SCHEMA_VERSION, valid_states=_RECEIPT_STATES
            )
        except (OSError, ValueError):
            continue
        start = raw.get("start") if isinstance(raw.get("start"), dict) else {}
        instance = start.get("persona_instance_id") or start.get("reused_instance_id")
        if instance and state in _CLAIMING and not (
                state == "accepted" and process_proven_gone(raw.get("owner_pid"), raw.get("owner_started"))):
            claimed.add(str(instance))
    return frozenset(claimed)


def running_room_seats(install_id: str, *, home: Path | None = None) -> frozenset[str] | None:
    """Instances of *install_id* holding a seat in a running room (RT-AGENT-INSTANCE-SAYS-WHEN-IT-SITS-IN-A-RUNNING-GROUP-CHAT).

    Read read-only from the run tables in *home*'s ``state.db`` (the head home by default: where the serve keeps
    its discussions), so asking never creates a store. ``None`` when that home holds no discussion store."""

    from sqlite_support import read_only_db_uri

    db = (home if home is not None else install_roots.get_hermes_head_home()) / "state.db"
    if not db.exists():
        return None
    with closing(sqlite3.connect(read_only_db_uri(db), uri=True, timeout=5.0)) as conn:
        try:
            return frozenset(row[0] for row in conn.execute(_SEATED, (install_id,)))
        except sqlite3.OperationalError:
            return None
