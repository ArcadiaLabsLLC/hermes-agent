"""Behavior tests for the room policy checkpoint's active-projection budget.

The budget is a host-declared bound, not a global: a native discussion admits
more rounds than stock Bot Mode and must be able to say so without changing
what a stock Group Chat projection will load.

Since v0.23.6 the checkpoint is a facade over the storage interface (``store``, ``placement``); the budget's
floor, the file's replay capacity and the transcript bound live in
``persistence/sqlite/gateway/hosted_room_policy.py``, so these tests read them there.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from gateway import hosted_rooms as rooms
from gateway import hosted_room_policy_checkpoint as checkpoint
from persistence.sqlite.gateway import hosted_room_policy as backend
from persistence_assembly import open_persistence, profile_scope

USER = {"kind": "user", "id": "desktop-user", "display_name": "User"}
MEMBER = {"kind": "member", "id": "ops", "profile": "ops"}
P = "profile"


@pytest.fixture(name="store")
def store_fixture(tmp_path):
    """A store handle on the test home (its ``state.db``), closed at teardown."""
    handle = open_persistence(profile_scope(home=tmp_path))
    yield handle
    handle.close()


def _capacity(db_path) -> int:
    with closing(sqlite3.connect(db_path)) as conn:
        return int(conn.execute("SELECT max_active_events FROM hosted_room_policy_capacity").fetchone()[0])


def _room(db, replies: int = checkpoint.MAX_ACTIVE_POLICY_EVENTS + 6) -> int:
    """One discussion whose active projection is deliberately over the default (``replies`` member answers)."""
    rooms.create_room(
        db, placement=P,
        room_id="room-1",
        name="Release room",
        members=[{"profile": "ops", "handle": "ops"}],
        authority_gateway_id="gateway-a",
        now=10,
    )
    rooms.append_event(
        db, placement=P,
        room_id="room-1",
        event_id="user-1",
        kind="message.user",
        actor=USER,
        payload={"text": "Open the discussion.", "thread_id": "thread-1"},
        authority_gateway_id="gateway-a",
        authority_epoch=1,
        now=11,
    )
    for index in range(replies):
        rooms.append_event(
            db, placement=P,
            room_id="room-1",
            event_id=f"member-{index}",
            kind="message.member",
            actor=MEMBER,
            payload={
                "text": f"Reply {index}.",
                "thread_id": "thread-1",
                "discussion_event_id": "user-1",
                "member_id": "ops",
            },
            authority_gateway_id="gateway-a",
            authority_epoch=1,
            now=12 + index,
        )
    return int(rooms.room_state(db, placement=P, room_id="room-1")["latest_seq"])


def test_active_policy_event_budget_bounds_the_projection_it_is_given(store):
    db = store
    latest_seq = _room(db)
    expected = checkpoint.MAX_ACTIVE_POLICY_EVENTS + 7  # the user turn plus its replies

    with pytest.raises(RuntimeError, match="active room policy projection exceeded its bound"):
        checkpoint.HostedRoomPolicyCheckpoint(db, placement=P).snapshot(
            room_id="room-1", latest_seq=latest_seq
        )

    # Positive control: identical room, identical events, one constructor
    # argument changed. Without it a passing bound proves nothing about which
    # events the projection actually held.
    raised = checkpoint.HostedRoomPolicyCheckpoint(db, placement=P, max_active_events=256)
    snapshot = raised.snapshot(room_id="room-1", latest_seq=latest_seq)
    assert len(snapshot.events) == expected


@pytest.mark.parametrize(
    "value",
    [0, -1, float(checkpoint.MAX_ACTIVE_POLICY_EVENTS), True, str(checkpoint.MAX_ACTIVE_POLICY_EVENTS)],
)
def test_active_policy_event_budget_refuses_values_it_cannot_honour(store, value):
    # Not a positive integer: no budget a host could mean (upstream v0.23.1's rule and message).
    with pytest.raises(ValueError, match="max_active_events must be a positive integer"):
        checkpoint.HostedRoomPolicyCheckpoint(store, placement=P, max_active_events=value)


def test_a_budget_below_the_stock_floor_does_not_shrink_the_stock_projection(tmp_path):
    """v0.23.1 floors the budget instead of refusing it: a host asking for fewer active events
    than stock Group Chat still loads the stock projection, and a larger budget is honoured.

    Killing mutation: drop ``max(MAX_ACTIVE_POLICY_EVENTS, ...)`` from ``_prepare``'s budget -> the
    63-budget snapshot of a 64-event stock projection raises.
    """
    low, high = tmp_path / "low", tmp_path / "high"
    for home in (low, high):
        home.mkdir()
    with open_persistence(profile_scope(home=low)) as store:
        # The user turn plus 63 replies: exactly the stock projection.
        latest_seq = _room(store, replies=checkpoint.MAX_ACTIVE_POLICY_EVENTS - 1)
        below = checkpoint.HostedRoomPolicyCheckpoint(
            store, placement=P, max_active_events=checkpoint.MAX_ACTIVE_POLICY_EVENTS - 1)
        snapshot = below.snapshot(room_id="room-1", latest_seq=latest_seq)
        assert len(snapshot.events) == checkpoint.MAX_ACTIVE_POLICY_EVENTS
    assert _capacity(low / "state.db") == checkpoint.MAX_ACTIVE_POLICY_EVENTS
    with open_persistence(profile_scope(home=high)) as store:
        latest_seq = _room(store, replies=1)
        checkpoint.HostedRoomPolicyCheckpoint(store, placement=P, max_active_events=1025).snapshot(
            room_id="room-1", latest_seq=latest_seq)
    assert _capacity(high / "state.db") == 1025


def test_the_transcript_bound_follows_the_instance_budget(store, tmp_path):
    """J2 A3 (RT-J2-HOSTED-ROOM-LIMITS): a raised active budget raises the transcript bound with it.

    Killing mutation: compare against the stock ``MAX_ACTIVE_POLICY_EVENTS`` instead of
    ``max_active_events`` in ``_discussion_events``' transcript bound -> the 256-budget read raises
    "thread policy transcript exceeded its bound".
    """
    db_path = tmp_path / "state.db"
    latest_seq = _room(store)
    raised = checkpoint.HostedRoomPolicyCheckpoint(store, placement=P, max_active_events=256)
    raised.snapshot(room_id="room-1", latest_seq=latest_seq)  # the schema, and the stock transcript
    retry = backend.MAX_ACTIVE_RETRY_RECEIPTS  # v0.23.1 bounds retry receipts beside the budget
    stock_bound = backend.MAX_THREAD_TRANSCRIPT_EVENTS * (checkpoint.MAX_ACTIVE_POLICY_EVENTS + retry + 2)
    over_default = stock_bound + 10  # over the stock instance's 3120, under the raised 7728
    assert over_default < backend.MAX_THREAD_TRANSCRIPT_EVENTS * (256 + retry + 2)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        template = conn.execute("SELECT * FROM hosted_room_events WHERE room_id='room-1' AND seq=?",
                                (latest_seq,)).fetchone()
        for offset in range(1, over_default + 1):
            seq = latest_seq + offset
            conn.execute("INSERT INTO hosted_room_events (room_id, seq, event_id, kind, actor_json, authority_epoch,"
                         " payload_json, created_at) VALUES (?, ?, ?, 'turn.started', ?, ?, ?, ?)",
                         ("room-1", seq, f"turn-{offset}", template["actor_json"], template["authority_epoch"],
                          template["payload_json"], template["created_at"]))
            conn.execute("INSERT INTO hosted_room_policy_transcript (room_id, thread_id, seq, kind) "
                         "VALUES ('room-1', 'thread-1', ?, 'turn.started')", (seq,))
        conn.commit()

        def read(budget):
            return backend._discussion_events(conn, room_id="room-1", thread_id="thread-1",
                discussion_event_id="no-active-rows", bound_error="active bound", max_active_events=budget)

        assert len(read(256)) > stock_bound
        # Positive control: the stock budget's transcript bound still holds on the same rows.
        with pytest.raises(RuntimeError, match="thread policy transcript exceeded its bound"):
            read(checkpoint.MAX_ACTIVE_POLICY_EVENTS)
    # The store keeps its highest budget across restarts (v0.23.1): the file records 256, so a stock
    # checkpoint on THIS store replays with the raised bound.
    assert _capacity(db_path) == 256
    checkpoint.HostedRoomPolicyCheckpoint(store, placement=P).snapshot(room_id="room-1", latest_seq=latest_seq)
    assert _capacity(db_path) == 256
