"""Turn receipts live in their own file, so their FULL commits never hold the room store's write lock.

RT-FLAKE-NATIVE-DISCUSSION-ROOM-DB-LOCKED: a receipt commit at ``synchronous=FULL`` fsyncs the WAL under the
write lock of the file it is in; in the shared ``state.db`` a stalled fsync refused every room, run and
definition writer past the 10 s busy timeout. The receipts live beside it.

Killing mutations (applied, red recorded, reverted — see the commit message):

* ``AttemptStore.__init__`` keeps ``self.db_path = Path(db_path)`` (receipts back in ``state.db``)
  -> ``test_a_held_receipt_write_does_not_block_a_room_write`` red (``database is locked``).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

from agent_runtime.discussions import AttemptStore

MEMBER = {"member_id": "m1", "session_id": "s1"}


def test_a_held_receipt_write_does_not_block_a_room_write(tmp_path):
    state = tmp_path / "state.db"
    store = AttemptStore(state)
    store.begin("run", "task", 1, MEMBER, "hello")
    # A receipt commit stalled in its fsync holds its file's write lock exactly like this.
    held = store.connect()
    held.execute("BEGIN IMMEDIATE")
    try:
        with closing(sqlite3.connect(state, timeout=0.2)) as room:
            room.execute("CREATE TABLE IF NOT EXISTS room_probe(x)")
            room.execute("BEGIN IMMEDIATE")
            room.execute("INSERT INTO room_probe VALUES (1)")
            room.execute("COMMIT")
    finally:
        held.rollback()
        held.close()

