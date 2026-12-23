"""A clock a person once wrote into a monitor is told on the monitor's answer until they set or dismiss it."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from agent_runtime.lens import LensStore
from agent_runtime.lens.calls import monitor_list
from agent_runtime.lens.wire_value import canonical_bytes
from tests.agent_runtime.lens.test_lens_exit_door import _monitor

CLOCK = {"every_ms": 86_400_000, "offset_ms": 46_800_000, "brief": "New listings"}


def _told(store: LensStore):
    [row] = monitor_list(store, None)["monitors"]
    assert row["clock_not_running"] == store.get("status")["clock_not_running"]
    return row["clock_not_running"]


def _with_clock(column: str) -> LensStore:
    """The monitor as a build that let monitors hold a clock left it in the store."""
    store, manifest = LensStore(), _monitor()
    store.create(manifest)
    if column == "body":
        store.seal("status")
    held = {**manifest, "schedule": CLOCK}
    with sqlite3.connect(store.path) as conn:
        conn.execute(f"UPDATE monitors SET {column} = ?", (canonical_bytes(held),))
        if column == "body":
            conn.execute("UPDATE monitors SET digest = ?", (hashlib.sha256(canonical_bytes(held)).hexdigest(),))
    return store


@pytest.mark.parametrize("column", ["draft", "body"])
def test_it_is_told_through_an_edit_until_it_is_dismissed(column):
    store = _with_clock(column)
    assert _told(store) == CLOCK
    store.create(_monitor(cap=2))
    assert _told(store) == CLOCK
    store.seal("status")
    assert _told(store) == CLOCK and "schedule" not in store.get("status")["sealed"]["manifest"]
    assert store.dismiss_clock("status")["clock_not_running"] is None
    assert _told(store) is None


def test_a_dismissed_clock_stays_dismissed_while_the_manifest_still_holds_it():
    store = _with_clock("body")
    store.dismiss_clock("status")
    store.create(_monitor(cap=2))
    store.seal("status")
    assert _told(store) is None


def test_a_monitor_that_never_held_one_tells_none():
    store = LensStore()
    store.create(_monitor())
    store.seal("status")
    assert _told(store) is None
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("SELECT count(*) FROM clocks_not_running").fetchone() == (0,)
