"""A pass of Lens opens its store once (``store_schema.kept_open``), and what it writes is there for everyone at once."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime

import pytest

from agent_runtime.lens import store_schema
from agent_runtime.lens.store import LensStore
from agent_runtime.lens.store_schema import kept_open, open_store_db

AT = datetime(2026, 10, 19, 12, tzinfo=UTC)


@pytest.fixture
def opens(monkeypatch):
    count, really = [], store_schema._opened
    monkeypatch.setattr(store_schema, "_opened", lambda path: count.append(path) or really(path))
    return count


def _rows(path):
    with open_store_db(path) as conn:
        return conn.execute("SELECT count(*) FROM lens_publications").fetchone()[0]


def _write(path, name):
    with open_store_db(path) as conn:
        conn.execute("INSERT INTO lens_publications VALUES (?, 'x')", (name,))


def test_a_pass_opens_the_store_once(opens):
    from agent_runtime.lens.poller import LensPoller

    store = LensStore()
    _write(store.path, "a")
    opens.clear()
    with kept_open():
        for _ in range(3):
            LensPoller(clock=lambda: AT).tick()
            store.monitors()
    assert len(opens) == 1 and not store.path.with_name(f"{store.path.name}-wal").exists(), "closed after the pass"
    store.monitors()
    assert len(opens) == 2


def test_another_thread_sees_each_write_of_a_pass_that_goes_on(tmp_path):
    path, seen = tmp_path / "lens.sqlite3", []
    with kept_open():
        _write(path, "a")
        other = threading.Thread(target=lambda: (seen.append(_rows(path)), _write(path, "b")))
        other.start()
        other.join(10)
        assert seen == [1] and _rows(path) == 2


def test_a_write_that_fails_leaves_nothing_and_the_pass_goes_on(tmp_path, opens):
    path = tmp_path / "lens.sqlite3"
    with kept_open():
        _write(path, "a")
        with pytest.raises(sqlite3.IntegrityError), open_store_db(path) as conn:
            conn.execute("INSERT INTO lens_publications VALUES ('b', 'x')")
            conn.execute("INSERT INTO lens_publications VALUES ('a', 'x')")
        assert _rows(path) == 1 and len(opens) == 2


def test_a_transaction_inside_another_has_its_own_connection(tmp_path):
    path = tmp_path / "lens.sqlite3"
    with kept_open():
        _write(path, "a")
        with open_store_db(path) as outer:
            outer.execute("INSERT INTO lens_publications VALUES ('b', 'x')")
            assert _rows(path) == 1, "not committed by the one inside"
        assert _rows(path) == 2
