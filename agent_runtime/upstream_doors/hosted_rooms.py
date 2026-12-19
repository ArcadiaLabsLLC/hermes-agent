"""Group Chat's hosted-room internals the discussions feature reads: the room store's file transaction, its row and
authority checks, the room verbs' argument checks, and the Discussion policy's private planner pieces the fork's
scheduled conclusion and round read build on. Nothing here decides; each door is the upstream name, read at call
time so a stub on ``gateway.hosted_rooms``, ``gateway.hosted_room_discussion`` or the SQLite room backend still
reaches it.

Hook-PR row (each door goes when upstream publishes its name):
- ``FH-UP-GROUP-CHAT-PUBLISHES-ITS-ROOM-TRANSACTION-AUTHORITY-AND-PLANNER-PIECES`` (Group Chat host surface, door J2
  of ``docs/agent-runtime-harness/planned/upstream-doors-2026-10-06.md``, issue #125258): every door below.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any, Callable, TypeVar

if TYPE_CHECKING:
    from persistence.gateway.hosted_rooms import HostedPlacement
    from persistence_assembly import Persistence

__layer__ = "models"
__all__ = [
    "discussion_bounded_int",
    "discussion_bounded_task_delta",
    "discussion_build_prompt",
    "discussion_identifier",
    "discussion_make_task_plan",
    "discussion_terminal_event_kinds",
    "discussion_thread_messages",
    "discussion_turn_id_match",
    "hosted_room_actor_id",
    "hosted_room_id",
    "hosted_room_positive_int",
    "hosted_room_read",
    "hosted_room_require_authority",
    "hosted_room_row_with_bytes",
    "hosted_room_synchronous",
    "hosted_room_table_exists",
    "hosted_room_with_bytes",
    "hosted_room_write",
]

T = TypeVar("T")


# The room store's file transaction (``SQLiteHostedRoomRepository._files``), under the backend's error translation.

def hosted_room_write(store: Persistence, placement: HostedPlacement, fn: Callable[[sqlite3.Connection], T]) -> T:
    """Run ``fn`` in an IMMEDIATE write transaction on the room file (``_files._hosted_write``)."""
    from persistence.sqlite._backend import translated

    with translated():
        return store.hosted_rooms._files._hosted_write(placement, fn, immediate=True)


def hosted_room_read(store: Persistence, placement: HostedPlacement, fn: Callable[[sqlite3.Connection], T]) -> T:
    """Run ``fn`` in a read on the room file (``_files._hosted_read``)."""
    from persistence.sqlite._backend import translated

    with translated():
        return store.hosted_rooms._files._hosted_read(placement, fn)


def hosted_room_table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Whether the room file holds table ``name`` (``_hosted_rooms_common.table_exists``)."""
    from persistence.sqlite.gateway._hosted_rooms_common import table_exists

    return table_exists(conn, name)


def hosted_room_synchronous(conn: sqlite3.Connection, level: str, *, db_label: str) -> None:
    """Set ``conn``'s ``PRAGMA synchronous`` to ``level``, never below FULL on macOS (``sqlite_support._apply_synchronous_pragma``,
    the setter the room store's own ``_connect_shared`` uses)."""
    from sqlite_support import _apply_synchronous_pragma

    _apply_synchronous_pragma(conn, level, db_label=db_label)


# The SQLite room backend's row and authority checks.

def hosted_room_row_with_bytes(conn: sqlite3.Connection, room_id: str) -> Any:
    """The room's row with its byte counts, refusing a missing room (``_room_row`` over ``_SELECT_ROOM_WITH_BYTES``)."""
    from persistence.sqlite.gateway import hosted_rooms as room_store

    return room_store._room_row(conn, room_store._SELECT_ROOM_WITH_BYTES, (room_id,), room_id)


def hosted_room_with_bytes(conn: sqlite3.Connection, room_id: str) -> Any:
    """The room's row with its byte counts, ``None`` when it is gone (``_SELECT_ROOM_WITH_BYTES``)."""
    from persistence.sqlite.gateway import hosted_rooms as room_store

    return conn.execute(room_store._SELECT_ROOM_WITH_BYTES, (room_id,)).fetchone()


def hosted_room_require_authority(room: Any, gateway_id: str, epoch: int, message: str) -> None:
    """Refuse unless ``gateway_id`` at ``epoch`` owns ``room`` (``_require_authority``)."""
    from persistence.sqlite.gateway import hosted_rooms as room_store

    room_store._require_authority(room, gateway_id, epoch, message)


# The room verbs' argument checks (``gateway.hosted_rooms``).

def hosted_room_id(value: Any) -> str:
    """A checked room id (``hosted_rooms._room_id``)."""
    from gateway import hosted_rooms

    return hosted_rooms._room_id(value)


def hosted_room_actor_id(value: Any, label: str) -> str:
    """A checked actor id (``hosted_rooms._actor_id``)."""
    from gateway import hosted_rooms

    return hosted_rooms._actor_id(value, label)


def hosted_room_positive_int(value: Any, label: str) -> int:
    """A checked positive integer (``hosted_rooms._require_positive_int``)."""
    from gateway import hosted_rooms

    return hosted_rooms._require_positive_int(value, label)


# The Discussion policy's private planner pieces (``gateway.hosted_room_discussion``).

def discussion_identifier(value: Any, *, label: str) -> str:
    """A checked Discussion identifier (``_identifier``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._identifier(value, label=label)


def discussion_terminal_event_kinds() -> Any:
    """The room event kinds that end a Discussion (``_TERMINAL_EVENT_KINDS``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._TERMINAL_EVENT_KINDS


def discussion_thread_messages(events: Any, discussion: Any) -> Any:
    """The topic's thread as the planner reads it (``_thread_messages``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._thread_messages(events, discussion)


def discussion_bounded_task_delta(messages: Any, **kwargs: Any) -> Any:
    """A member's bounded unseen messages and attachments (``_bounded_task_delta``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._bounded_task_delta(messages, **kwargs)


def discussion_build_prompt(**kwargs: Any) -> Any:
    """A member turn's prompt (``_build_prompt``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._build_prompt(**kwargs)


def discussion_make_task_plan(**kwargs: Any) -> Any:
    """A planned member task (``_make_task_plan``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._make_task_plan(**kwargs)


def discussion_turn_id_match(turn_id: str) -> Any:
    """``turn_id`` against the Discussion coordinate grammar, ``None`` when it is not one (``_TURN_ID_RE``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._TURN_ID_RE.fullmatch(turn_id)


def discussion_bounded_int(value: int, *, message: str) -> int:
    """A checked bounded integer (``_bounded_int``)."""
    from gateway import hosted_room_discussion

    return hosted_room_discussion._bounded_int(value, message=message)
