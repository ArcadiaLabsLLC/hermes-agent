"""The store opens its connections with ``PRAGMA synchronous=OFF`` under test (suite-speed, lane r-state).

The test venv's SQLite (3.50.4) carries the WAL-reset bug, so ``hermes_state`` runs every
store in ``journal_mode=DELETE``; ``SessionDB``'s writer connection is ``isolation_level=None``,
so each schema statement and each autocommitted row is a journal create + fsync + delete.
Measured 2026-10-18 on the test-tmp drive: the schema script 0.20 s at the compile-time
``synchronous=FULL`` against 0.017 s at ``OFF``; ``test_hermes_state.py``'s 2,500-row
``executemany`` ran past the 30 s per-test timeout. Under the bundled gate's load that is
~10 s of SETUP per test (diagnosis.jsonl, features run 2026-10-17).

``synchronous`` only decides whether a commit survives an OS crash or power loss. No test
can observe one, so every assertion keeps its meaning; what a test CAN read is the
``PRAGMA synchronous`` value, so the level is set right after ``sqlite3.connect`` and before
``apply_database_pragmas``: a test that configures ``database.synchronous`` still gets its
level on the connection. macOS is left alone (``_enforce_macos_synchronous_full`` is a
subject there). Scope: connections ``persistence.sqlite._holder.StoreHolder`` opens through
``_connect_tracked_db`` (writer, repair; a ``mode=ro`` reader is left alone: it commits nothing, and its
``PRAGMA`` reads the schema, so under a held store it waited a second busy timeout and doubled every reader's
patience, ``tests/persistence_sqlite/core/test_reader_patience.py``), and every connection a store hands to the shared door
``sqlite_support.apply_wal_with_fallback`` (h1-setup: the API server's run-idempotency store
paid 0.2 s of fsyncs per ``APIServerAdapter``, 7.2 s of ``test_session_api.py``'s setup; the
level is set before the door runs, so a configured ``database.synchronous`` still wins; the
door's own subject, ``tests/persistence_sqlite/core``, keeps the bare door). Raw
``sqlite3.connect`` calls in tests are untouched.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

import pytest

#: The store's connections open through this module's ``_connect_tracked_db`` (``StoreHolder``).
_HOLDER_MODULE = "persistence.sqlite._holder"

#: What the sandbox sets; the chain contract pins it.
TEST_SYNCHRONOUS_LEVEL = 0


def _no_fsync(original):
    def connect_tracked_db_no_fsync(path, tracking_path=None, **kwargs):
        conn = original(path, tracking_path=tracking_path, **kwargs)
        if kwargs.get("uri") and "mode=ro" in str(path):
            return conn  # a reader commits nothing, and the PRAGMA waits a second busy timeout under a held store
        with contextlib.suppress(Exception):  # a test's connection double may not speak SQL
            conn.execute(f"PRAGMA synchronous={TEST_SYNCHRONOUS_LEVEL}")
        return conn

    connect_tracked_db_no_fsync.__wrapped__ = original
    connect_tracked_db_no_fsync._hermes_chain_wrapper = True  # re-made per test: not a template key
    return connect_tracked_db_no_fsync


def _no_fsync_door(original):
    def apply_wal_with_fallback_no_fsync(conn, *args, **kwargs):
        with contextlib.suppress(Exception):  # a test's connection double may not speak SQL
            conn.execute(f"PRAGMA synchronous={TEST_SYNCHRONOUS_LEVEL}")
        return original(conn, *args, **kwargs)

    apply_wal_with_fallback_no_fsync.__wrapped__ = original
    apply_wal_with_fallback_no_fsync._hermes_chain_wrapper = True  # re-made per test: not a template key
    return apply_wal_with_fallback_no_fsync


@pytest.fixture(autouse=True)
def _state_db_no_fsync(request, monkeypatch):
    if sys.platform == "darwin":
        return
    holder = sys.modules.get(_HOLDER_MODULE)
    if holder is not None:
        original = getattr(holder, "_connect_tracked_db", None)
        if original is not None and getattr(original, "__wrapped__", None) is None:
            monkeypatch.setattr(holder, "_connect_tracked_db", _no_fsync(original))
    # The other stores (run idempotency, response store, kanban, discord recovery, dispatch) open a
    # raw ``sqlite3.connect`` and pass it through the shared door; each looks the door up at call time.
    # ``tests/persistence_sqlite/core`` is the door's subject: its WAL tests trace the statements the door emits.
    if Path(str(request.node.path)).parent.match("persistence_sqlite/core"):
        return
    wal = sys.modules.get("sqlite_support")
    door = getattr(wal, "apply_wal_with_fallback", None) if wal is not None else None
    if door is not None and getattr(door, "__wrapped__", None) is None:
        wrapped = _no_fsync_door(door)
        monkeypatch.setattr(wal, "apply_wal_with_fallback", wrapped)
