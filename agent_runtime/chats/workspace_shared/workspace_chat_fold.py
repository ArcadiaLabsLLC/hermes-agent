"""One SHARED chat store per workspace per namespace, folded turn by turn from every writer's log (H-P6).

Plan ``docs/agent-runtime-harness/planned/project-slots-and-shared-chats-2026-10-29.md`` §6, re-homed on the
workspace (RT-WS-ABSORB-RETIRE-PROJECT). Shared chats never enter an agent's own ``state.db``: they are
folded into ``workspace_chat_store_path(workspace)``, the ``state.db`` of a folder shaped like a
Hermes profile home (``workspace_chat_store_home``), so upstream's store door opens it unchanged —
:func:`open_shared_store` (the fold's writer) and :func:`shared_store_reader` answer
``persistence_assembly``'s own handles (schema, FTS and search come with
it; owner ruling 2026-12-03, no ``SessionDB`` subclass). It is NEVER a chat head:
``chat_session_scope`` cannot resolve to it and ``is_canonical_session_persistence`` answers False for
the handle, so no turn guard, writer or memory pass treats it as an agent's chat persistence. A store
an older build left at ``workspace_chats/<id>.db`` is not read (no migration: the next fold refills
the folder's store from the chats folder). The session
source is ``workspace_shared`` and the UNIQUE index ``workspace_shared_message_uid_unique``, which every
writable open makes sure of (:func:`_ensure_uid_index`).

* **The fold** (:func:`fold`) reads every ``<session>/<writer>.jsonl`` of the chats folder from the byte
  offset it recorded last time (``workspace_chat_fold_path``; complete lines only) and inserts each
  line whose ``turn_uid`` the store does not hold yet — idempotent BY TURN, never by session, so a chat
  continued on two machines folds turn by turn in ``(ts, seq)`` order and a re-pull folds nothing twice.
  A UNIQUE index on ``messages.message_uid`` backs the check. A session row is created on its first
  turn with ``source = "workspace_shared"`` and the author's ``persona_instance_id`` in ``model_config``.
* **The folder** is the chats folder as this machine sees it at the remote tip: Hermes's own worktree
  of the chats slot (``workspace_chat_export.chats_writer``), synced before a fold — which carries every
  writer's pushed lines, this machine's own included, so the store is complete on every machine.
* **When**: after every local export (the turn-end hook), on ``runtime.workspace.chat.fold``, after each
  realm pull (:func:`fold_realm_workspaces`), and — for a workspace in no realm — on the serve's bounded
  tick (``agent_runtime.serve_process.queued_turns.start_realmless_fold_ticker``, round-robin,
  ``REALMLESS_FOLD_LIMIT`` per tick).
* **Drop** (:func:`drop_chats`): when the chats share turns off, the store, its offsets and the export
  cursors go — and nothing else: the agent's own ``state.db``, the git folder and every other
  workspace's store are untouched.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils import atomic_json_write

from agent_runtime.chats.locations import workspace_chat_store_home
from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all

__layer__ = "stores"

SHARED_SOURCE = "workspace_shared"
UNIQUE_UID_INDEX = "workspace_shared_message_uid_unique"


def open_shared_store(home: Any) -> Any:
    """The fold's writable handle on the home's shared store: ``persistence_assembly.open_persistence`` over
    the store folder (created here), its UNIQUE uid index made sure of; the caller closes it."""

    from persistence_assembly import open_persistence, profile_scope

    folder = workspace_chat_store_home(_home(home).id)
    folder.mkdir(parents=True, exist_ok=True)
    handle = open_persistence(profile_scope(home=folder), eager=True)
    try:
        session_db_execute_write(handle, _ensure_uid_index)
    except BaseException:
        handle.close()
        raise
    return handle


@contextmanager
def shared_store_reader(home: Any) -> Iterator[Any]:
    """A read-only handle on the home's shared store (``persistence_assembly.open_persistence_reader``),
    closed on exit; ``None`` when the store does not exist (a read creates nothing)."""

    from persistence_assembly import open_persistence_reader

    folder = workspace_chat_store_home(_home(home).id)
    if not (folder / "state.db").is_file():
        yield None
        return
    with open_persistence_reader(folder) as handle:
        handle.ready()
        yield handle


def _ensure_uid_index(conn: sqlite3.Connection) -> None:
    conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {UNIQUE_UID_INDEX} ON messages(message_uid)")


def _home(home: Any):
    from agent_runtime.chats.workspace_shared.workspace_chat_export import home_of

    return home_of(home)


def _offsets(home: Any) -> dict[str, int]:
    try:
        held = json.loads(home.fold_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    files = held.get("files") if isinstance(held, dict) else None
    return {str(k): int(v) for k, v in (files or {}).items() if isinstance(v, int) and v >= 0}


def _write_offsets(home: Any, files: dict[str, int]) -> None:
    target = home.fold_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_write(target, {**home.tag(), "files": dict(sorted(files.items()))}, indent=2, sort_keys=True)


def _read_new(path: Path, offset: int) -> tuple[list[dict[str, Any]], int, int]:
    """``(lines, new offset, malformed)`` from ``offset``: complete lines only; a shrunk file re-reads from 0."""

    data = path.read_bytes()
    if len(data) < offset:
        offset = 0  # rewritten under us: refold from the start, idempotent by turn id
    end = data.rfind(b"\n") + 1
    lines, malformed = [], 0
    for raw in data[offset:end].splitlines() if end > offset else []:
        try:
            line = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            malformed += 1
            continue
        if isinstance(line, dict) and isinstance(line.get("turn_uid"), str) and line["turn_uid"]:
            lines.append(line)
        else:
            malformed += 1
    return lines, max(end, offset), malformed


def _held_uids(db: Any, uids: list[str]) -> set[str]:
    found: set[str] = set()
    for start in range(0, len(uids), 500):
        chunk = uids[start:start + 500]
        found.update(row[0] for row in session_db_read_all(
            db, f"SELECT message_uid FROM messages WHERE message_uid IN ({','.join('?' * len(chunk))})", chunk))
    return found


def fold_shared_chat_folder(home: Any, folder: Path) -> dict[str, Any]:
    """Fold every new line under ``folder`` (``<session>/<writer>.jsonl``) into the shared store; the counts."""

    from persistence.conversation.messages import NewMessage

    from agent_runtime.observability import receipts

    home = _home(home)
    offsets = _offsets(home)
    db = open_shared_store(home)
    inserted, skipped, malformed, sessions = 0, 0, 0, set()
    try:
        for session_dir in sorted(p for p in Path(folder).iterdir() if p.is_dir()) if Path(folder).is_dir() else []:
            pending: list[tuple[float, int, str, dict[str, Any]]] = []
            for log in sorted(session_dir.glob("*.jsonl")):
                rel = f"{session_dir.name}/{log.name}"
                lines, offsets[rel], bad = _read_new(log, offsets.get(rel, 0))
                malformed += bad
                pending.extend((float(line.get("ts") or 0.0), int(line.get("seq") or 0), log.name, line)
                               for line in lines)
            if not pending:
                continue
            pending.sort(key=lambda item: item[:3])
            held = _held_uids(db, [item[3]["turn_uid"] for item in pending])
            session_id = session_dir.name
            for _ts, _seq, _writer, line in pending:
                if line["turn_uid"] in held:
                    skipped += 1
                    continue
                _ensure_session(db, session_id, line)
                try:
                    db.messages.append(session_id, NewMessage.from_live({
                        "role": str(line.get("role") or "user"), "content": line.get("content"),
                        "tool_name": line.get("tool_name"), "tool_calls": line.get("tool_calls"),
                        "timestamp": line.get("ts"), "message_uid": line["turn_uid"]}))
                except sqlite3.IntegrityError:  # the UNIQUE index: a turn another fold already inserted
                    skipped += 1
                    continue
                held.add(line["turn_uid"])
                inserted += 1
                sessions.add(session_id)
    finally:
        db.close()
    _write_offsets(home, offsets)
    result = {**home.tag(), "inserted": inserted, "skipped": skipped, "malformed": malformed,
              "sessions": sorted(sessions)}
    if inserted or malformed:
        receipts.emit("workspace_chat.folded", **result)
    return result


def _ensure_session(db: Any, session_id: str, line: dict[str, Any]) -> None:
    from persistence.conversation.sessions import NewSession

    if db.sessions.get(session_id) is not None:
        return
    author = line.get("author") if isinstance(line.get("author"), dict) else {}
    db.sessions.create(NewSession(session_id=session_id, source=SHARED_SOURCE, model_config={
        "persona_instance_id": author.get("persona_instance_id"), "profile_id": author.get("profile_id"),
        "shared_from_machine": author.get("machine_id")}))


def fold_from_remote(home: Any) -> dict[str, Any]:
    """Sync Hermes's worktree of the chats slot to the remote tip, then fold its chats folder."""

    from agent_runtime.chats.workspace_shared.workspace_chat_export import chats_writer

    home = _home(home)
    writer, folder = chats_writer(home)
    root = writer.sync(stale_ok=True)
    return {**fold_shared_chat_folder(home, root / writer.brain_root / folder if folder != "." else root / writer.brain_root),
            "stale": writer.stale}


#: How many workspaces one realm pull folds (each is a git fetch of the chats slot); the rest wait for the next pull.
FOLD_ON_PULL_LIMIT = 8


def fold_realm_workspaces(realm_id: str, *, limit: int = FOLD_ON_PULL_LIMIT) -> dict[str, Any]:
    """After a realm pull: fetch-and-fold every workspace of the realm whose chats are shared.

    The chats folder travels by git in the chats slot, never in the realm subtree, so without this a
    machine that only READS a shared chat would fold peers' turns only when it exported one of its own
    (row RT-PROJECT-CHAT-FOLD-WITHOUT-SENDING). Bounded to ``limit`` workspaces per pull, sorted by id; a
    workspace whose chats folder is not bound here, or whose fetch is refused, is accounted and skipped —
    a fold never fails the pull.
    """

    from agent_runtime.chats.workspace_shared.workspace_chat_export import ChatHome
    from agent_runtime.store import WorkspaceStore

    live = sorted(ws.id for ws in WorkspaceStore().list_all(include_archived=False) if ws.realm_id == realm_id)
    shared = _chats_shared([ChatHome(ws) for ws in live])
    return _fold_each(shared[:limit], deferred=shared[limit:])


def realmless_shared_homes() -> list[Any]:
    """The shared-chat workspaces of this namespace in no realm — no realm pull ever folds them, sorted."""

    from agent_runtime.chats.workspace_shared.workspace_chat_export import ChatHome
    from agent_runtime.store import WorkspaceStore

    return _chats_shared([ChatHome(ws.id) for ws in sorted(WorkspaceStore().list_all(include_archived=False),
                                                           key=lambda ws: ws.id) if not ws.realm_id])


#: How often the serve folds its realm-less shared workspaces, and how many one tick fetches.
REALMLESS_FOLD_TICK_S = 300.0
REALMLESS_FOLD_LIMIT = FOLD_ON_PULL_LIMIT


def fold_realmless_workspaces(*, limit: int = REALMLESS_FOLD_LIMIT, cursor: int = 0) -> dict[str, Any]:
    """One serve tick's fetch-and-fold of the realm-less shared workspaces (row RT-PROJECT-CHAT-FOLD-REALMLESS).

    A workspace in no realm may still share its chats (the publish decision is the local allow), but no
    realm pull reaches it. ``limit`` per tick, starting at ``cursor`` (mod the count) so a namespace with
    more than ``limit`` of them is folded round-robin; ``next_cursor`` is where the next tick starts.
    """

    shared = realmless_shared_homes()
    if not shared:
        return {"folded": [], "skipped": [], "deferred": [], "next_cursor": 0}
    start = cursor % len(shared)
    ring = shared[start:] + shared[:start]
    return {**_fold_each(ring[:limit], deferred=ring[limit:]),
            "next_cursor": (start + min(limit, len(shared))) % len(shared)}


def _chats_shared(homes: list[Any]) -> list[Any]:
    from agent_runtime.workspaces import category

    return [home for home in homes if category(home.record(), "chats").get("shared")]


def _fold_each(homes: list[Any], *, deferred: list[Any]) -> dict[str, Any]:
    """Fetch-and-fold each home; a refused or unbound one is accounted in ``skipped``, never raised."""

    from agent_runtime.work import WorkRefused
    from agent_runtime.workspaces import SlotRefused

    folded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for home in homes:
        try:
            result = fold_from_remote(home)
        except SlotRefused as exc:
            skipped.append({**home.tag(), "reason": exc.reason})
            continue
        except (WorkRefused, OSError) as exc:
            skipped.append({**home.tag(), "reason": getattr(getattr(exc, "reason", None), "value", type(exc).__name__)})
            continue
        folded.append({**home.tag(), "inserted": result.get("inserted", 0), "stale": bool(result.get("stale"))})
    return {"folded": folded, "skipped": skipped, "deferred": [home.id for home in deferred]}


def drop_chats(home: Any, *, reason: str) -> dict[str, Any]:
    """Delete the home's shared store, its fold offsets and its export cursors — and nothing else."""

    from agent_runtime.observability import receipts

    home = _home(home)
    store_home = workspace_chat_store_home(home.id)
    removed = []
    if store_home.is_dir():
        from persistence_assembly import close_stores_under

        close_stores_under(store_home)  # a fold's shared backend still open in this process lets go first
        shutil.rmtree(store_home)
        removed.append(store_home.name + "/")
    if home.fold_path().exists():
        home.fold_path().unlink()
        removed.append(home.fold_path().name)
    cursors = home.exports_dir()
    if cursors.is_dir():
        shutil.rmtree(cursors)
        removed.append(cursors.name + "/")
    receipts.emit("workspace_chat.store_dropped", **home.tag(), reason=reason, removed=removed)
    return {**home.tag(), "removed": removed}


@dataclass(frozen=True)
class _ChatsUnsharedListener:
    """Drops a workspace's shared chats when it announces their share turned off. Equal listeners are one."""

    hears: str

    def __call__(self, event_type: str, payload: Mapping[str, Any]) -> None:
        if event_type == self.hears and payload.get("workspace_id"):
            drop_chats(str(payload["workspace_id"]), reason="chats_unshared")


def register_chats_unshared_listener(event: str) -> None:
    """Hear the workspaces feature's chats-unshared announce (``event``: its ``CHATS_UNSHARED``, handed in by the
    wiring) in the serve scope bound now (none bound: nothing is kept), so unsharing a workspace's chats drops its
    shared store. Idempotent per scope."""

    from agent_runtime.store import add_store_event_listener

    add_store_event_listener(_ChatsUnsharedListener(event))
