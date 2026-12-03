"""The autouse store template's contract (D3.11, h1-setup).

``tests/_downstream/session_db_template.py`` is autouse for every test (the chain registers
it): a WRITER open of an absent store is seeded from a stripped template and is then the
fresh store the production code would have built (same schema, pragmas, ``state_meta``
keys and sidecars; its own identity); a READ open of an absent store is untouched; a test
marked ``fresh_schema_path`` gets the production open alone.
"""

from __future__ import annotations

import os
import sqlite3

import pytest

import persistence.sqlite._holder  # imported at collection, so the chain finds it at setup
from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

_PRAGMAS = ("user_version", "auto_vacuum", "page_size", "journal_mode", "freelist_count", "page_count", "encoding")


def _shape(path):
    conn = sqlite3.connect(str(path))
    try:
        return {
            "master": sorted(conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master").fetchall(), key=repr),
            "pragmas": {name: conn.execute(f"PRAGMA {name}").fetchone()[0] for name in _PRAGMAS},
            "schema_version": conn.execute("SELECT * FROM schema_version").fetchall(),
            "meta_keys": sorted(row[0] for row in conn.execute("SELECT key FROM state_meta")),
            "meta": dict(conn.execute("SELECT key, value FROM state_meta").fetchall()),
            "application_id": conn.execute("PRAGMA application_id").fetchone()[0],
        }
    finally:
        conn.close()


def _sidecars(path):
    return sorted(p.name[len(path.name):] for p in path.parent.iterdir() if p.name.startswith(path.name))


def _open(path):
    """A writer open of the store at *path* (a profile home's ``state.db``), closed at once."""
    open_persistence(profile_scope(home=path.parent), eager=True).close()


def _fresh(path):
    """A store built by the production open alone, as an opted-out test gets it."""
    from tests._downstream import session_db_template as template

    template._BUILDING.active = True
    try:
        _open(path)
    finally:
        template._BUILDING.active = False


def test_a_seeded_store_is_the_fresh_store_with_its_own_identity(tmp_path):
    """Mutation: drop ``_strip``'s ``DELETE FROM state_meta`` (every seeded store then shares the
    template's ``store_instance_id`` and file generation)."""
    fresh = tmp_path / "fresh" / "state.db"
    fresh.parent.mkdir()
    _fresh(fresh)
    seeded = [tmp_path / f"seeded{i}" / "state.db" for i in range(2)]
    for path in seeded:
        _open(path)

    want = _shape(fresh)
    for path in seeded:
        got = _shape(path)
        for part in ("master", "pragmas", "schema_version", "meta_keys"):
            assert got[part] == want[part], part
        assert got["application_id"] != 0
        assert _sidecars(path) == _sidecars(fresh)
    first, second = (_shape(path) for path in seeded)
    for key in ("store_instance_id", "store_created_at_utc", "db_file_generation"):
        assert first["meta"][key] != second["meta"][key], key
    assert first["application_id"] != second["application_id"]


def test_the_chains_per_test_wrappers_do_not_split_the_template(monkeypatch, tmp_path_factory):
    """The fsync wrapper is re-made for every test, and the sandbox paths (home, lock dir) move
    with every test; a key that saw them would build a template per test (measured: 245 builds
    for 245 tests in ``test_hermes_state.py``). Mutations: drop the ``CHAIN_WRAPPER_ATTR`` filter
    in ``_attr_ids``; make ``_token`` return ``id(value)`` first."""
    import sys

    from persistence.sqlite import _holder

    from tests._downstream import session_db_template as template
    from tests._downstream import state_db_no_fsync

    if sys.platform == "darwin":
        pytest.skip("macOS keeps synchronous=FULL: no per-test wrapper there")
    sandbox = os.path.normcase(str(tmp_path_factory.getbasetemp()))
    before = template.template_key(sandbox)
    current = _holder._connect_tracked_db
    monkeypatch.setattr(_holder, "_connect_tracked_db",
                        state_db_no_fsync._no_fsync(getattr(current, "__wrapped__", current)))
    monkeypatch.setenv("HERMES_GATEWAY_LOCK_DIR", str(tmp_path_factory.mktemp("other_locks")))
    assert template.template_key(sandbox) == before


def test_a_patched_state_module_gets_its_own_template(tmp_path, monkeypatch):
    """Mutation: drop the ``persistence.sqlite*`` module identities from ``template_key``."""
    from persistence.sqlite import _schema

    from tests._downstream import session_db_template as template

    _open(tmp_path / "a" / "state.db")
    before = template.BUILDS["count"]
    # A new code object for a name the merged tag has (the retirement scan judges patch targets
    # against it); same behaviour, new identity — the patch the key must see.
    holder = _schema._holder_cmdline
    monkeypatch.setattr(_schema, "_holder_cmdline", lambda pid: holder(pid))
    _open(tmp_path / "b" / "state.db")
    assert template.BUILDS["count"] == before + 1


def test_a_read_open_of_an_absent_store_creates_nothing(tmp_path):
    path = tmp_path / "absent" / "state.db"
    with pytest.raises(Exception):
        with open_persistence_reader(path.parent) as reader:
            reader.ready()

    assert not path.exists(), "a READ created the store"


def test_the_fixture_is_on_for_an_unmarked_test():
    assert persistence.sqlite._holder.StoreHolder._open_writer.__name__ == "seeded_open_writer"


@pytest.mark.fresh_schema_path
def test_a_fresh_schema_path_test_gets_the_production_open():
    assert persistence.sqlite._holder.StoreHolder._open_writer.__name__ != "seeded_open_writer"
