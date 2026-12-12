"""Group Chat meeting-transcript retention opt-ins — fork-owned, beside ``gateway/hosted_rooms.py``.

``pin_room_history`` / ``unpin_room_history`` moved here unchanged from the upstream
``gateway/hosted_rooms.py`` (footprint audit 2026-10-15, lane G). What stays upstream-side is
the seam they rely on: ``MAX_RETAINED_ROOM_HISTORIES``, ``RoomHistoryRetentionFullError``, the
``hosted_room_history_pins`` entry in ``_DEPENDENT_TABLES`` and the prune's pinned-room ordering
(in ``persistence/sqlite/gateway/hosted_rooms.py`` since v0.23.6).

Since v0.23.6 a hosted room lives behind the storage interface: each function takes the caller's
store handle and the ``placement`` naming the room file, as upstream's ``gateway.hosted_rooms``
verbs do. The interface has no retention verb, so the bodies run in the room repository's own
transaction on that file (``SQLiteHostedRoomRepository._files``) and read the backend's row and
authority helpers. Those reaches are import-layers exceptions waiting on door J2 of
``docs/agent-runtime-harness/planned/upstream-doors-2026-10-06.md`` (Group Chat host surface,
issue #125258). ``MAX_RETAINED_ROOM_HISTORIES`` is read through ``gateway.hosted_rooms`` at CALL
time, so a stub there still reaches the cap.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any, Callable, TypeVar

from gateway import hosted_rooms as rooms
from persistence.gateway.hosted_rooms import HostedPlacement
from persistence.sqlite._backend import translated
from persistence.sqlite.gateway import hosted_rooms as room_store
from persistence.sqlite.gateway._hosted_rooms_common import table_exists

if TYPE_CHECKING:
    from persistence_assembly import Persistence

__layer__ = "models"


T = TypeVar("T")


def _write(store: Persistence, placement: HostedPlacement, fn: Callable[[sqlite3.Connection], T]) -> T:
    with translated():
        return store.hosted_rooms._files._hosted_write(placement, fn, immediate=True)


def _read(store: Persistence, placement: HostedPlacement, fn: Callable[[sqlite3.Connection], T]) -> T:
    with translated():
        return store.hosted_rooms._files._hosted_read(placement, fn)


def discussion_display_evidence(store: Persistence, *, placement: HostedPlacement, room_id: str,
                                through_seq: int) -> dict[str, Any]:
    """Read only the current topic's display facts from the durable room history."""
    def read(conn: sqlite3.Connection) -> dict[str, Any]:
        topic = conn.execute(
            """SELECT COALESCE(MAX(seq), 0) FROM hosted_room_events
               WHERE room_id=? AND kind='message.user' AND seq<=?""", (room_id, through_seq)).fetchone()[0]
        bounds = (room_id, topic, through_seq)
        completion = conn.execute(
            """SELECT json_extract(payload_json, '$.reason_code') FROM hosted_room_events
               WHERE room_id=? AND kind='room.activity' AND seq>? AND seq<=?
               ORDER BY seq DESC LIMIT 1""", bounds).fetchone()
        round_index = conn.execute(
            """SELECT json_extract(payload_json, '$.round_index') AS round_index FROM hosted_room_events
               WHERE room_id=? AND seq>? AND seq<=? AND round_index IS NOT NULL
               ORDER BY seq DESC LIMIT 1""", bounds).fetchone()
        failed = conn.execute(
            """WITH outcomes AS (
                   SELECT json_extract(payload_json, '$.member_id') AS member_id, kind,
                          ROW_NUMBER() OVER (PARTITION BY json_extract(payload_json, '$.member_id')
                                             ORDER BY seq DESC) AS rank
                   FROM hosted_room_events WHERE room_id=? AND seq>? AND seq<=?
                     AND kind IN ('turn.failed', 'turn.settled', 'turn.cancelled')
               )
               SELECT member_id FROM outcomes WHERE rank=1 AND kind='turn.failed' AND member_id IS NOT NULL
               ORDER BY member_id""", bounds)
        return {"topic_seq": topic, "finished": completion is not None,
                "reason": completion[0] if completion else None,
                "round_index": round_index[0] if round_index else None,
                "failed_member_ids": [row[0] for row in failed]}
    return _read(store, placement, read)


def pin_room_history(
    store: Persistence, *, placement: HostedPlacement, room_id: Any, expected_gateway_id: Any, expected_epoch: Any
) -> None:
    """Retain a meeting's public log after disband, without retaining active writers.

    A host embedding Group Chat as a finite meeting has a separate explicit End:
    that ends execution, not the user's right to read its transcript. Pin BEFORE
    disband, in the same owning gateway. This generic retention opt-in changes
    neither stock deleted-chat behavior nor gateway byte limits.

    Refusal is TYPED (``history_retention_full``) so a host can report it rather
    than surface a bare storage message. A retention claim is never a lifecycle
    authority: a caller that cannot pin must still be able to finish its meeting.
    """
    room_id = rooms._room_id(room_id)
    expected_gateway_id = rooms._actor_id(expected_gateway_id, "expected_gateway_id")
    rooms._require_positive_int(expected_epoch, "expected_epoch")
    cap = rooms.MAX_RETAINED_ROOM_HISTORIES

    def write(conn: sqlite3.Connection) -> None:
        room = room_store._room_row(conn, room_store._SELECT_ROOM_WITH_BYTES, (room_id,), room_id)
        room_store._require_authority(room, expected_gateway_id, expected_epoch, "stale hosted room authority")
        conn.execute("CREATE TABLE IF NOT EXISTS hosted_room_history_pins (room_id TEXT PRIMARY KEY)")
        if conn.execute("SELECT 1 FROM hosted_room_history_pins WHERE room_id=?", (room_id,)).fetchone():
            return
        if conn.execute("SELECT COUNT(*) FROM hosted_room_history_pins").fetchone()[0] >= cap:
            raise rooms.RoomHistoryRetentionFullError("retained room history limit reached")
        conn.execute("INSERT INTO hosted_room_history_pins VALUES(?)", (room_id,))

    _write(store, placement, write)


def unpin_room_history(
    store: Persistence, *, placement: HostedPlacement, room_id: Any, expected_gateway_id: Any, expected_epoch: Any
) -> bool:
    """Release one retention opt-in; ordinary deleted-chat retention applies again.

    The inverse of :func:`pin_room_history`, and the reason the pin table cannot
    grow without a valve. A pin outlives its room row only as litter, so when the
    room is already gone the leftover is dropped without an authority check —
    there is nothing left to be authoritative about. Returns whether a pin was
    actually removed.
    """
    room_id = rooms._room_id(room_id)
    expected_gateway_id = rooms._actor_id(expected_gateway_id, "expected_gateway_id")
    expected_epoch = rooms._require_positive_int(expected_epoch, "expected_epoch")

    def write(conn: sqlite3.Connection) -> bool:
        if not table_exists(conn, "hosted_room_history_pins"):
            return False
        room = conn.execute(room_store._SELECT_ROOM_WITH_BYTES, (room_id,)).fetchone()
        if room is not None:
            room_store._require_authority(room, expected_gateway_id, expected_epoch, "stale hosted room authority")
        return conn.execute("DELETE FROM hosted_room_history_pins WHERE room_id=?", (room_id,)).rowcount > 0

    return _write(store, placement, write)


def live_room_pins(store: Persistence, *, placement: HostedPlacement) -> list[str]:
    """Room ids holding a retention pin while their room is still live (not disbanded).

    A pin is taken only to outlive a disband; on a live room it is a leftover from a
    crash between pin and disband (or a disband that was deferred), and no prune lane
    reclaims it — age and tombstone lanes exempt pins, the byte lane reads disbanded
    rooms only. The host clears these at start-up (RT-DISCUSSION-RETENTION-PIN-LEAK,
    owner ruling 2026-10-15).
    """
    def read(conn: sqlite3.Connection) -> list[str]:
        if not table_exists(conn, "hosted_room_history_pins"):
            return []
        return [row[0] for row in conn.execute(
            "SELECT p.room_id FROM hosted_room_history_pins p JOIN hosted_rooms r ON r.room_id=p.room_id "
            "WHERE r.disbanded_at IS NULL ORDER BY p.room_id")]

    return _read(store, placement, read)
