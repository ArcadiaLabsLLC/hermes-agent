"""The ``clocks_not_running`` table: a clock a person once wrote into a monitor, which nothing runs.

A monitor holds no clock (``manifest``: a new one that has ``schedule`` is refused, a stored one is read without it).
What the person had set is still told, as ``clock_not_running`` on the monitor's answer, until they set it as a work
schedule or dismiss it. It is read from the stored manifest itself; a write that replaces that manifest keeps it here
first, so an edit never loses it without a word. A row with no clock says it is settled."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

__layer__ = "stores"

__all__ = ["clock_not_running", "keep_clock", "kept_clocks", "settle_clock"]


def _written_clock(row: sqlite3.Row) -> dict[str, Any] | None:
    """The clock in the waiting draft, else in the sealed body."""

    for stored in (row["draft"], row["body"]):
        clock = None if stored is None else json.loads(bytes(stored) if isinstance(stored, memoryview) else stored).get("schedule")
        if isinstance(clock, dict):
            return clock
    return None


def kept_clocks(conn: sqlite3.Connection, monitor_id: str | None = None) -> dict[str, dict[str, Any] | None]:
    """``monitor_id -> its kept clock``, None where it is settled."""

    where, args = ("", ()) if monitor_id is None else (" WHERE monitor_id = ?", (monitor_id,))
    return {name: None if clock is None else json.loads(clock)
            for name, clock in map(tuple, conn.execute(f"SELECT monitor_id, clock FROM clocks_not_running{where}", args))}


def clock_not_running(row: sqlite3.Row, kept: dict[str, dict[str, Any] | None]) -> dict[str, Any] | None:
    return kept[row["monitor_id"]] if row["monitor_id"] in kept else _written_clock(row)


def keep_clock(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    """Called before a write replaces *row*'s draft or body."""

    # MUTATION: skip this and test_clock_not_running's edited monitor forgets the clock it had.
    if (clock := _written_clock(row)) is not None:
        conn.execute("INSERT OR IGNORE INTO clocks_not_running VALUES (?, ?)",
                     (row["monitor_id"], json.dumps(clock, sort_keys=True)))


def settle_clock(conn: sqlite3.Connection, monitor_id: str) -> None:
    conn.execute("INSERT OR REPLACE INTO clocks_not_running VALUES (?, NULL)", (monitor_id,))
