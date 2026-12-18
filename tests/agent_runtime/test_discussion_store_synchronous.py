"""Each discussion store opens at its ruled durability level (RT-FLAKE-NATIVE-DISCUSSION-ROOM-DB-LOCKED).

Owner RULED 2026-11-09: the room and run stores commit at ``synchronous=NORMAL`` (a FULL commit's WAL fsync held
the shared ``state.db`` write lock past the 10 s busy timeout under a disk storm); the attempt receipts stay
``FULL``, since a rolled-back claim would let a turn run twice. Read back from real connections on one file.
"""

from __future__ import annotations

import sys
from contextlib import closing

from agent_runtime.discussions import AttemptStore
from agent_runtime.discussions import DefinitionStore
from agent_runtime.discussions import RunStore
from gateway import hosted_rooms
from persistence.sqlite.gateway._hosted_rooms_schema import ROOMS_STEP
from persistence.sqlite.gateway._hosted_store import _connect_shared
from persistence.sqlite.gateway.hosted_room_driver import DRIVER_STEP

NORMAL, FULL = 1, 2


def _level(conn) -> int:
    with closing(conn):
        return conn.execute("PRAGMA synchronous").fetchone()[0]


def test_attempt_receipts_stay_full(tmp_path):
    """Killing mutation: ``AttemptStore.connect`` drops ``synchronous="FULL"`` (the NORMAL default) -> red."""

    assert _level(AttemptStore(tmp_path / "state.db").connect()) == FULL


def test_room_and_run_stores_commit_at_normal(tmp_path):
    """Killing mutation: ``hosted_rooms_common.connect``'s ``synchronous`` default back to ``None`` (the build
    default, FULL), or the ``# fork:`` line in ``persistence/sqlite/gateway/_hosted_store._connect_shared``
    removed -> red."""

    db = tmp_path / "state.db"
    definitions = DefinitionStore(db)
    assert _level(definitions._connect()) == NORMAL
    assert _level(RunStore(definitions).connect()) == NORMAL
    assert _level(hosted_rooms._connect(db)) == NORMAL
    # The driver's and the policy checkpoint's tables moved into upstream's hosted-room store (v0.23.6):
    # each opens its write connection with its own schema step (the policy's is the rooms step).
    assert _level(_connect_shared(db, (DRIVER_STEP,))) == NORMAL
    assert _level(_connect_shared(db, (ROOMS_STEP,))) == NORMAL


def test_macos_keeps_full_on_the_room_stores(tmp_path, monkeypatch):
    """The Darwin floor still wins: NORMAL is refused there, FULL kept."""

    monkeypatch.setattr(sys, "platform", "darwin")
    assert _level(hosted_rooms._connect(tmp_path / "state.db")) == FULL


def test_model_claim_has_its_own_full_sync_writer(tmp_path):
    runs = RunStore(DefinitionStore(tmp_path / "state.db"))
    assert _level(runs._model_writer()) == FULL
    assert _level(runs.connect()) == NORMAL
