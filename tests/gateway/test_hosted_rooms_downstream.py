"""Fork-owned tests moved out of ``tests/gateway/test_hosted_rooms.py`` (seam Stage 5).

Same names and assertions; since v0.23.6 they drive a store handle with ``placement='profile'`` (the
profile's ``state.db``) as upstream's own tests do, and patch the prune's caps where the prune now
lives (``persistence.sqlite.gateway.hosted_rooms``).
"""

from __future__ import annotations

import sqlite3
import pytest
from gateway import hosted_rooms as rooms
from gateway import hosted_room_history_pins as pins
from persistence.sqlite.gateway import hosted_rooms as backend_rooms

from tests.gateway.test_hosted_rooms import (  # upstream names the moved tests use
    USER,
    _append,
    _create,
    _disband,
    handle_fixture,  # noqa: F401 - the ``handle`` fixture
)

P = "profile"


def _pin(handle, room_id="room-1", *, gateway="gateway-a", epoch=1):
    return pins.pin_room_history(
        handle, placement=P, room_id=room_id, expected_gateway_id=gateway, expected_epoch=epoch
    )


def _unpin(handle, room_id, *, gateway="gateway-a", epoch=1):
    return pins.unpin_room_history(
        handle, placement=P, room_id=room_id, expected_gateway_id=gateway, expected_epoch=epoch
    )


def _state(handle, room_id):
    return rooms.room_state(handle, placement=P, room_id=room_id, include_disbanded=True)


def _pins(db) -> set[str]:
    with sqlite3.connect(db) as conn:
        if (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table'"
                " AND name='hosted_room_history_pins'"
            ).fetchone()
            is None
        ):
            return set()
        return {
            str(row[0])
            for row in conn.execute("SELECT room_id FROM hosted_room_history_pins")
        }


def _event_bytes(db) -> dict[str, int]:
    with sqlite3.connect(db) as conn:
        return {
            str(row[0]): int(row[1])
            for row in conn.execute("SELECT room_id, event_bytes FROM hosted_rooms")
        }


def _fill(handle, room_id, *, text="x" * 2000, now=11):
    _append(
        handle,
        room_id=room_id,
        event_id=f"{room_id}-note",
        kind="message.user",
        actor=USER,
        payload={"text": text, "thread_id": "thread-1"},
        now=now,
    )


def test_pinned_history_is_exempt_from_the_age_sweep(handle, tmp_path):
    db = tmp_path / "state.db"
    h = handle
    for room_id in ("room-pinned", "room-plain"):
        _create(h, room_id)
        _fill(h, room_id)
    _pin(h, "room-pinned")
    _disband(h, room_id="room-pinned", now=20)
    _disband(h, room_id="room-plain", now=20)

    removed = rooms.prune_disbanded_rooms(
        h, placement=P, now=20 + backend_rooms.DISBANDED_ROOM_RETENTION_SECONDS + 1
    )

    # The unpinned twin is the positive control: same age, same payload shape.
    assert removed == 1
    assert (
        _state(h, "room-pinned")["room_id"]
        == "room-pinned"
    )
    with pytest.raises(rooms.RoomNotFoundError):
        _state(h, "room-plain")


@pytest.mark.parametrize("pinned", [False, True])
def test_pinned_tombstones_take_no_stock_tombstone_slot(handle, tmp_path, monkeypatch, pinned):
    db = tmp_path / "state.db"
    h = handle
    monkeypatch.setattr(backend_rooms, "MAX_DISBANDED_ROOM_TOMBSTONES", 1)
    for room_id in ("room-plain", "room-kept"):
        _create(h, room_id)
    if pinned:
        _pin(h, "room-kept")
    _disband(h, room_id="room-plain", now=20)
    _disband(h, room_id="room-kept", now=21)

    # Unpinned (control): the cap keeps only the newest tombstone, room-kept.
    # Pinned: room-kept is retained by its pin, so room-plain is the only stock
    # tombstone and fits the cap of one.
    assert _state(h, "room-kept")["room_id"] == "room-kept"
    if pinned:
        assert _state(h, "room-plain")["room_id"] == "room-plain"
    else:
        with pytest.raises(rooms.RoomNotFoundError):
            _state(h, "room-plain")


def test_byte_budget_reclaims_unpinned_history_before_pinned_history(
    handle,
    tmp_path,
    monkeypatch,
):
    db = tmp_path / "state.db"
    h = handle
    for room_id in ("room-pinned", "room-plain", "room-live"):
        _create(h, room_id)
        _fill(h, room_id)
    _pin(h, "room-pinned")
    # The PINNED room is the OLDER tombstone, so stock oldest-first reclaim would
    # take it first: reclaiming the newer unpinned room can only be pinned-last
    # ordering, never the untouched order.
    _disband(h, room_id="room-pinned", now=20)
    _disband(h, room_id="room-plain", now=21)
    sizes = _event_bytes(db)
    monkeypatch.setattr(
        backend_rooms,
        "MAX_GATEWAY_EVENT_BYTES",
        sum(sizes.values()) - sizes["room-plain"] + 500,
    )

    _append(
        h,
        room_id="room-live",
        event_id="pressure",
        kind="message.user",
        actor=USER,
        payload={"text": "tiny", "thread_id": "thread-1"},
        now=30,
    )

    assert (
        _state(h, "room-pinned")["room_id"]
        == "room-pinned"
    )
    assert _pins(db) == {"room-pinned"}
    with pytest.raises(rooms.RoomNotFoundError):
        _state(h, "room-plain")


def test_byte_budget_still_reclaims_pinned_history_and_drops_its_pin(
    handle,
    tmp_path,
    monkeypatch,
):
    db = tmp_path / "state.db"
    h = handle
    for room_id in ("room-pinned", "room-live"):
        _create(h, room_id)
        _fill(h, room_id)
    _pin(h, "room-pinned")
    _disband(h, room_id="room-pinned", now=20)
    # Only the live room's own history fits: retention must not be able to wedge
    # a host above its byte budget, or every later append fails closed instead.
    monkeypatch.setattr(
        backend_rooms, "MAX_GATEWAY_EVENT_BYTES", _event_bytes(db)["room-live"] + 500
    )

    _append(
        h,
        room_id="room-live",
        event_id="pressure",
        kind="message.user",
        actor=USER,
        payload={"text": "tiny", "thread_id": "thread-1"},
        now=30,
    )

    with pytest.raises(rooms.RoomNotFoundError):
        _state(h, "room-pinned")
    # The pin died with the payload it named, rather than outliving it as litter.
    assert _pins(db) == set()


def test_retention_limit_is_typed_and_unpin_frees_a_slot(handle, tmp_path, monkeypatch):
    db = tmp_path / "state.db"
    h = handle
    for room_id in ("room-first", "room-second"):
        _create(h, room_id)
    monkeypatch.setattr(rooms, "MAX_RETAINED_ROOM_HISTORIES", 1)
    _pin(h, "room-first")

    with pytest.raises(rooms.RoomHistoryRetentionFullError) as refusal:
        _pin(h, "room-second")

    assert refusal.value.reason == "history_retention_full"
    assert isinstance(refusal.value, rooms.HostedRoomError)
    assert _unpin(h, "room-first")
    assert not _unpin(h, "room-first")
    # Positive control: the identical pin that was refused now succeeds.
    _pin(h, "room-second")
    assert _pins(db) == {"room-second"}


def test_unpin_rejects_stale_authority_and_tolerates_an_unused_store(handle, tmp_path):
    db = tmp_path / "state.db"
    h = handle
    _create(h, "room-1")

    assert not _unpin(h, "room-1")
    _pin(h, "room-1")
    with pytest.raises(rooms.AuthorityConflictError):
        _unpin(h, "room-1", gateway="gateway-b")

    assert _pins(db) == {"room-1"}
