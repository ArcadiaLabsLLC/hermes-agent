"""The development v1 cutover runs only against disposable databases."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest

from agent_runtime.discussions import DefinitionStore, DefinitionError, RunStore, DiscussionError
from agent_runtime.discussions import run_schema


def _legacy(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version=73")
        for name, version in (("schema", 1), ("runs_schema", 4)):
            db.execute(f"CREATE TABLE mc_discussion_{name}(singleton INTEGER PRIMARY KEY, version INTEGER)")
            db.execute(f"INSERT INTO mc_discussion_{name} VALUES(1,?)", (version,))
        for table in ("sessions", "hosted_rooms", "mc_discussion_definitions", "mc_discussion_runs",
                      "mc_discussion_edits", "mc_discussion_commands", "mc_discussion_members",
                      "mc_discussion_instance_claims", "mc_discussion_table_claims"):
            db.execute(f"CREATE TABLE {table}(id TEXT)")
            db.execute(f"INSERT INTO {table} VALUES('keep-or-count')")


def test_v2_two_openers_and_ownership_checks(tmp_path, caplog):
    path = tmp_path / "state.db"
    _legacy(path)
    definitions = DefinitionStore(path)
    runs = RunStore(definitions)

    def version(open_db):
        with closing(open_db()) as db:
            return db.execute("SELECT version FROM mc_discussion_schema").fetchone()[0]

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(version, (definitions._connect, runs.connect))) == [2, 2]
    with closing(runs.connect()) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 73
        for table in ("sessions", "hosted_rooms"):
            assert db.execute(f"SELECT id FROM {table}").fetchone()[0] == "keep-or-count"
        for table in run_schema._CATALOG:
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
            assert caplog.messages.count(f"Discussion v2 cutover dropping 1 rows from {table}") == 1
        for name in ("definitions", "edits", "runs", "table_claims"):
            table = "mc_discussion_" + name
            schema = db.execute("SELECT sql FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
            assert "owner_scope TEXT NOT NULL CHECK(length(owner_scope) > 0 AND owner_scope = trim(owner_scope))" in schema
        for owner in (None, "", " ", " x", "x "):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO mc_discussion_table_claims VALUES(?, 'w', 't', 'r')", (owner,))
        for owner in ("a"*64, "b"*64):
            db.execute("INSERT INTO mc_discussion_table_claims VALUES(?, 'w', 't', ?)", (owner, owner))


def test_interrupted_cutover_rolls_back_every_table(tmp_path, monkeypatch):
    path = tmp_path / "state.db"
    _legacy(path)
    monkeypatch.setattr(run_schema, "_DDL", (*run_schema._DDL, "SELECT * FROM deliberately_missing"))
    with pytest.raises(sqlite3.OperationalError):
        DefinitionStore(path)._connect()
    with closing(sqlite3.connect(path)) as db:
        for table in run_schema._CATALOG:
            assert db.execute(f"SELECT id FROM {table}").fetchone()[0] == "keep-or-count"
        assert db.execute("SELECT version FROM mc_discussion_schema").fetchone()[0] == 1
        assert db.execute("SELECT version FROM mc_discussion_runs_schema").fetchone()[0] == 4


@pytest.mark.parametrize("marker,exc", [("schema", DefinitionError), ("runs_schema", DiscussionError)])
def test_future_versions_never_reset(tmp_path, marker, exc):
    path = tmp_path / "state.db"
    _legacy(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(f"UPDATE mc_discussion_{marker} SET version=99")
    definitions = DefinitionStore(path)
    for connect in (RunStore(definitions).connect, definitions._connect):
        with pytest.raises(exc):
            connect()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT id FROM mc_discussion_runs").fetchone()[0] == "keep-or-count"
