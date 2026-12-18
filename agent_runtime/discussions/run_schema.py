"""Discussion run schema; initialized under one SQLite write transaction."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence

from .run_values import DiscussionError
from .member_schema import MEMBER_COLUMNS

__layer__ = "stores"

_RUN_COLUMNS = """(
    run_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, table_id TEXT,
    start_key TEXT NOT NULL, request_digest TEXT NOT NULL, revision INTEGER NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('initializing','open','stopping','paused','ending','ended','failed')),
    initial_json TEXT NOT NULL, topic TEXT NOT NULL, actor_id TEXT NOT NULL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, error TEXT,
    UNIQUE(workspace_id,start_key))"""


def versioned_schema(version_table: str, version: int, ddl: Sequence[str], refusal: Callable[[], Exception],
                     ) -> tuple[Callable[[sqlite3.Connection], bool], Callable[[sqlite3.Connection], None]]:
    """A single-version schema's ``ready``/``initialize`` pair for ``connect``.

    ``ready`` is False with no version table, True at exactly one row equal to *version*, and raises
    ``refusal()`` for anything else. ``initialize`` runs *ddl* (which creates *version_table*) and
    records *version*; it rechecks ``ready`` first, AFTER ``connect`` takes the IMMEDIATE lock."""
    def ready(conn: sqlite3.Connection) -> bool:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (version_table,)).fetchone() is None:
            return False
        rows = conn.execute(f"SELECT version FROM {version_table}").fetchall()
        if len(rows) != 1 or rows[0][0] != version:
            raise refusal()
        return True

    def initialize(conn: sqlite3.Connection) -> None:
        if ready(conn):
            return
        for statement in ddl:
            conn.execute(statement)
        conn.execute(f"INSERT INTO {version_table}(singleton, version) VALUES (1, ?)", (version,))

    return ready, initialize


_INDEX = "CREATE INDEX mc_discussion_runs_workspace ON mc_discussion_runs(workspace_id,created_at,run_id)"


_RUN_DDL = (
    "CREATE TABLE mc_discussion_runs_schema (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL)",
    "CREATE TABLE mc_discussion_runs " + _RUN_COLUMNS,
    _INDEX,
    """CREATE TABLE mc_discussion_table_claims (
        workspace_id TEXT NOT NULL, table_id TEXT NOT NULL, run_id TEXT NOT NULL UNIQUE,
        PRIMARY KEY(workspace_id,table_id))""",
    """CREATE TABLE mc_discussion_instance_claims (
        install_id TEXT NOT NULL, instance_id TEXT NOT NULL, run_id TEXT NOT NULL,
        PRIMARY KEY(install_id,instance_id))""",
    "CREATE TABLE mc_discussion_members " + MEMBER_COLUMNS,
    """CREATE TABLE mc_discussion_commands (
        run_id TEXT NOT NULL, command_key TEXT NOT NULL, operation TEXT NOT NULL,
        digest TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        created_at REAL NOT NULL, PRIMARY KEY(run_id,command_key))""",
)

#: Version 4 is the only schema read; an older store refuses (no upgrade path is kept).
run_schema_ready, initialize_runs = versioned_schema(
    "mc_discussion_runs_schema", 4, _RUN_DDL, lambda: DiscussionError("unsupported_run_schema"))


def index_admissions(conn: sqlite3.Connection) -> None:
    """Index the existing run catalog without changing a run, its identity or schema.

    Install the insert trigger and build its initial index under one writer.
    The high water never moves backwards, even after removal or VACUUM.
    """
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='mc_discussion_admissions'").fetchone():
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='mc_discussion_admissions'").fetchone():
            conn.execute("""CREATE TABLE mc_discussion_admissions (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL UNIQUE)""")
            conn.execute("""INSERT INTO mc_discussion_admissions(run_id)
                SELECT run_id FROM mc_discussion_runs ORDER BY created_at,run_id""")
            conn.execute("""CREATE TRIGGER mc_discussion_admitted AFTER INSERT ON mc_discussion_runs
                BEGIN INSERT INTO mc_discussion_admissions(run_id) VALUES(NEW.run_id); END""")
            conn.execute("""CREATE INDEX mc_discussion_account ON mc_discussion_runs(
                json_extract(initial_json,'$.client_scope'), created_at DESC, run_id DESC)""")
            conn.execute("""CREATE INDEX mc_discussion_account_workspace ON mc_discussion_runs(
                json_extract(initial_json,'$.client_scope'), workspace_id, created_at DESC, run_id DESC)""")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
