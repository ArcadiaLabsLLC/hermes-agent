"""Downstream stable ordering and call-time session-store isolation contracts, at the storage door.

Since v0.23.6 ``hermes_state`` is upstream's forwarder: the store a no-arg open lands on is
``persistence_assembly.profile_scope()``, read at call time, and the import-time
``DEFAULT_DB_PATH`` pin and its ``_default_db_path`` resolver are gone (a retired hook just stops).
"""
import pytest

from persistence.conversation.sessions import SessionOrder, SessionQuery, SessionWindow
from persistence_assembly import open_persistence, profile_scope, store_location
from tests.fixtures.storage_holder import raw_holder
from tests.fixtures.storage_seed import seed_session


@pytest.fixture
def store(tmp_path):
    handle = open_persistence(profile_scope(home=tmp_path))
    try:
        yield handle
    finally:
        handle.close()


def test_a_no_arg_open_honors_hermes_home_env_at_call_time(tmp_path, monkeypatch):
    """A no-arg open must resolve ``HERMES_HOME`` live.

    Regression: a store path frozen at import sent a test's (or an in-process profile switch's)
    writes into whatever home existed at import — on a dev box, the live profile's ``state.db``.
    """
    home = tmp_path / "home"
    monkeypatch.setenv("HERMES_HOME", str(home))

    assert store_location(profile_scope()) == home / "state.db"
    handle = open_persistence(profile_scope())
    try:
        # End-to-end: the row is written under the redirected home.
        seed_session(handle, "iso-1", "cli")
        assert (home / "state.db").exists()
        assert handle.sessions.get("iso-1") is not None
    finally:
        handle.close()


def test_rich_list_orders_deterministically_on_started_at_tie(store):
    """Sessions sharing a ``started_at`` must sort by a stable tiebreak.

    Regression: the ``started_at`` order alone sorted two sessions created in the same clock tick
    in an undefined order — an intermittent flake (``test_rich_list_cwd_prefix_filter``) whenever
    ``time.time()`` tied. Force the tie and assert the ``s.id DESC`` tiebreak (v0.23.6 ships it).
    """
    seed_session(store, "s1", "cli")
    seed_session(store, "s2", "cli")
    # Collapse both onto the same started_at — the flake condition.
    raw_holder(store)._execute_write(lambda conn: conn.execute("UPDATE sessions SET started_at = 1000.0"))

    for _ in range(5):
        ids = [entry.session.session_id for entry in store.sessions.list_sessions(
            SessionQuery(order=SessionOrder.STARTED_AT), SessionWindow(limit=20))]
        assert ids == ["s2", "s1"], f"unstable tie ordering: {ids}"
