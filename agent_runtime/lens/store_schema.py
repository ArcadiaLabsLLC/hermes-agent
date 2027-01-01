"""The ONE open of the Lens store file: its schema, its lock and its commit point.

:func:`open_store_db` is every Lens write's transaction (``LensStore._db``): it creates the file's
directory, opens the SQLite file in WAL mode, creates every table with all of its columns, and commits
once, moving the store revision when any row changed (``RT-LENS-STORE-HAS-ONE-REVISION``). A store an
older build wrote is not upgraded: its missing columns are not added.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .revision import bump_store_revision, install_visible_revisions

__layer__ = "stores"

__all__ = ["kept_open", "open_store_db"]

# One writer per store file: a lock per file, so another home's store never waits on this one.
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.RLock:
    """The one lock of the store file at ``path`` (keyed by its absolute path), made on first use."""

    key = str(Path(path).absolute())
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = _LOCKS[key] = threading.RLock()
        return lock


_SCHEMA = """
CREATE TABLE IF NOT EXISTS monitors (
  monitor_id TEXT PRIMARY KEY, state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
  digest TEXT, body BLOB, draft BLOB, updated_ms INTEGER NOT NULL,
  proposed INTEGER NOT NULL DEFAULT 0, proposed_by TEXT, workspace_id TEXT, client_scope TEXT,
  recipe_hash TEXT, draft_recipe_hash TEXT);
CREATE TABLE IF NOT EXISTS clocks_not_running (monitor_id TEXT PRIMARY KEY, clock TEXT);
CREATE TABLE IF NOT EXISTS lens_publications (monitor_id TEXT PRIMARY KEY, digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS observations (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, sequence INTEGER NOT NULL,
  observed_ms INTEGER NOT NULL, received_ms INTEGER NOT NULL, value REAL, reason TEXT NOT NULL,
  http_status INTEGER, revision INTEGER, PRIMARY KEY (monitor_id, feed_id, sequence));
CREATE INDEX IF NOT EXISTS observations_by_time ON observations (monitor_id, feed_id, observed_ms);
CREATE TABLE IF NOT EXISTS feed_sequences (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, last INTEGER NOT NULL, PRIMARY KEY (monitor_id, feed_id));
CREATE TABLE IF NOT EXISTS rollups (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, minute_ms INTEGER NOT NULL, samples INTEGER NOT NULL,
  gaps INTEGER NOT NULL, minimum REAL, maximum REAL, total REAL,
  PRIMARY KEY (monitor_id, feed_id, minute_ms));
CREATE TABLE IF NOT EXISTS episodes (
  id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, rule_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
  state TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS episodes_by_rule ON episodes (monitor_id, rule_id, ordinal);
CREATE TABLE IF NOT EXISTS receipts (
  episode_id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, turn_id TEXT NOT NULL, session_id TEXT,
  started_ms INTEGER NOT NULL, finished_ms INTEGER, outcome TEXT NOT NULL,
  artifact_handles TEXT NOT NULL DEFAULT '[]', files TEXT NOT NULL DEFAULT '[]', tool_admission TEXT NOT NULL,
  digest_id TEXT, rules_verdict TEXT, decided_by TEXT, rules_check_tokens INTEGER);
CREATE INDEX IF NOT EXISTS receipts_by_monitor ON receipts (monitor_id, started_ms);
CREATE TABLE IF NOT EXISTS receipt_rollups (
  monitor_id TEXT NOT NULL, day_ms INTEGER NOT NULL, outcome TEXT NOT NULL, count INTEGER NOT NULL,
  PRIMARY KEY (monitor_id, day_ms, outcome));
CREATE TABLE IF NOT EXISTS ingress_routes (
  route_id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, kind TEXT NOT NULL, secret_ref TEXT NOT NULL,
  mapping TEXT NOT NULL, created_ms INTEGER NOT NULL, auth TEXT NOT NULL DEFAULT 'hmac');
"""


#: This thread's open stores by file, while it is inside :func:`kept_open`.
_MINE = threading.local()


@contextmanager
def kept_open() -> Iterator[None]:
    """Inside, this thread opens a store once and not for each thing it reads or writes. For one pass, never for a
    program's life: a store that was cleared away is seen by the next pass. Each transaction still commits by itself."""

    if getattr(_MINE, "kept", None) is not None:
        yield
        return
    _MINE.kept = {}
    try:
        yield
    finally:
        kept, _MINE.kept = _MINE.kept, None
        for conn in kept.values():
            conn.close()


def _opened(path: Path) -> sqlite3.Connection:
    from .budget import add_budget_tables
    from .store_actions import add_action_tables
    from .undo import add_undo_tables

    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(_SCHEMA)
        add_budget_tables(conn)
        add_action_tables(conn)
        add_undo_tables(conn)
        install_visible_revisions(conn)
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def open_store_db(path: Path) -> Iterator[sqlite3.Connection]:
    """THE commit point: every Lens write runs in one of these transactions, and a transaction
    that changed any row moves the store revision once, inside the same transaction (``RT-LENS-STORE-HAS-ONE-REVISION``)."""

    kept, at = getattr(_MINE, "kept", None), str(Path(path).absolute())
    with _lock_for(path):
        # Taken out while it is in use: a transaction inside another one has a connection of its own.
        # MUTATION: open anew each time and test_a_pass_opens_the_store_once counts one for each read.
        conn = (kept.pop(at, None) if kept is not None else None) or _opened(path)
        try:
            with conn:
                before = conn.total_changes
                yield conn
                if conn.total_changes != before:
                    bump_store_revision(conn)
            conn.row_factory = None  # some ask for rows by name
            if kept is not None and at not in kept:
                kept[at], conn = conn, None
        finally:
            if conn is not None:
                conn.close()
