"""Discussion run schema; initialized under one SQLite write transaction."""
from __future__ import annotations

import sqlite3
import logging

from .definitions import DefinitionError
from collections.abc import Callable, Sequence

from .run_values import DiscussionError
from .member_schema import MEMBER_COLUMNS

__layer__ = "stores"

def connect(
    db_path, *, db_label: str, ready: Callable[[sqlite3.Connection], bool],
    initialize: Callable[[sqlite3.Connection], None], lock_retries: int = 1,
    synchronous: str | None = "NORMAL") -> sqlite3.Connection:
    """Open the shared root store: WAL, foreign keys, then ``initialize`` in one IMMEDIATE txn if not ``ready``.

    Multiple profile gateways share this database, so every schema transition is serialized in SQLite
    itself: a crash rolls back the whole DDL/data migration and another process can safely retry it.
    (Upstream dropped its copy from ``gateway/hosted_rooms_common.py`` at v1.0.7, b5a7f00a3d; the discussion
    stores are its only callers.)

    ``synchronous`` (set after open, the schema init committing at the build default) defaults to NORMAL for the room and run stores: a FULL commit's WAL fsync held the shared
    write lock past the 10 s busy timeout under a disk storm (RT-FLAKE-NATIVE-DISCUSSION-ROOM-DB-LOCKED, owner
    RULED 2026-11-09). WAL keeps them consistent; a power loss can roll back their last commits. A receipt store
    passes ``"FULL"``.
    """
    def _initialize(conn: sqlite3.Connection) -> None:
        if not ready(conn):
            try:
                conn.execute("BEGIN IMMEDIATE")
                initialize(conn)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    # Late import: a gateway that outlives an on-disk upgrade has the OLD sqlite_util cached.
    from hermes_cli.sqlite_util import open_db
    from agent_runtime.upstream_doors import hosted_room_synchronous

    conn = open_db(db_path, db_label=db_label, busy_timeout_ms=10_000, foreign_keys=True,
                   wal_lock_retries=lock_retries, initialize=_initialize)
    if synchronous is not None:
        try:
            hosted_room_synchronous(conn, synchronous, db_label=db_label)
        except BaseException:
            conn.close()
            raise
    return conn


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


# One migration owner. The run marker also fences older pinned harnesses.
_OWNER = "owner_scope TEXT NOT NULL CHECK(length(owner_scope) > 0 AND owner_scope = trim(owner_scope))"
_SCHEMA = "mc_discussion_schema"
_RUNS = "mc_discussion_runs_schema"
_DDL = (
    f"""CREATE TABLE mc_discussion_definitions (
        kind TEXT NOT NULL CHECK(kind IN ('table','preset')),
        {_OWNER}, workspace_id TEXT NOT NULL, definition_id TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 9007199254740991),
        document TEXT NOT NULL, preset_origin TEXT, deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0,1)),
        PRIMARY KEY(kind,owner_scope,workspace_id,definition_id))""",
    f"""CREATE TABLE mc_discussion_edits (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        {_OWNER}, workspace_id TEXT NOT NULL,
        edit_key TEXT NOT NULL, intent TEXT NOT NULL, definition_seq INTEGER NOT NULL,
        outcome TEXT NOT NULL, notice TEXT NOT NULL,
        UNIQUE(owner_scope,workspace_id,edit_key), UNIQUE(owner_scope,workspace_id,definition_seq))""",
    f"""CREATE TABLE mc_discussion_runs (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL UNIQUE,
        {_OWNER}, workspace_id TEXT NOT NULL, table_id TEXT,
        start_key TEXT NOT NULL, request_digest TEXT NOT NULL, revision INTEGER NOT NULL,
        phase TEXT NOT NULL CHECK(phase IN ('initializing','open','stopping','paused','ending','ended','failed')),
        initial_json TEXT NOT NULL, topic TEXT NOT NULL, actor_id TEXT NOT NULL,
        created_at REAL NOT NULL, updated_at REAL NOT NULL, error TEXT,
        UNIQUE(owner_scope,workspace_id,start_key))""",
    "CREATE INDEX mc_discussion_account ON mc_discussion_runs(owner_scope,created_at DESC,run_id DESC)",
    "CREATE INDEX mc_discussion_account_workspace ON mc_discussion_runs(owner_scope,workspace_id,created_at DESC,run_id DESC)",
    "CREATE INDEX mc_discussion_operator ON mc_discussion_runs(created_at DESC,run_id DESC)",
    f"""CREATE TABLE mc_discussion_table_claims (
        {_OWNER}, workspace_id TEXT NOT NULL, table_id TEXT NOT NULL, run_id TEXT NOT NULL UNIQUE,
        PRIMARY KEY(owner_scope,workspace_id,table_id))""",
    """CREATE TABLE mc_discussion_instance_claims (
        install_id TEXT NOT NULL, instance_id TEXT NOT NULL, run_id TEXT NOT NULL,
        PRIMARY KEY(install_id,instance_id))""",
    "CREATE TABLE mc_discussion_members " + MEMBER_COLUMNS,
    """CREATE TABLE mc_discussion_commands (
        run_id TEXT NOT NULL, command_key TEXT NOT NULL, operation TEXT NOT NULL,
        digest TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        created_at REAL NOT NULL, PRIMARY KEY(run_id,command_key))""",
)
_CATALOG = ("mc_discussion_definitions", "mc_discussion_runs", "mc_discussion_edits",
            "mc_discussion_table_claims", "mc_discussion_instance_claims",
            "mc_discussion_members", "mc_discussion_commands")


def _version(conn, table):
    versions = conn.execute(f"SELECT version FROM {table}").fetchall()
    return versions[0][0] if len(versions) == 1 else -1


def run_schema_ready(conn):
    # See both markers in a single snapshot, even across a competing first open.
    if not conn.in_transaction:
        conn.execute("BEGIN")
        try:
            return run_schema_ready(conn)
        finally:
            conn.rollback()
    tables = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'mc_discussion_%'")}
    if "mc_discussion_attempts_schema" in tables and _version(conn, "mc_discussion_attempts_schema") != 1:
        raise DiscussionError("unsupported_attempt_schema")
    version = _version(conn, _SCHEMA) if _SCHEMA in tables else 0
    runs = _version(conn, _RUNS) if _RUNS in tables else 0
    if version not in (0, 1, 2) or (version == 0 and (_SCHEMA in tables or tables.intersection(_CATALOG))):
        raise DefinitionError("unsupported_schema", "discussion_definitions")
    if runs != (5 if version == 2 else 4) and not (version < 2 and _RUNS not in tables and
                                                  "mc_discussion_runs" not in tables):
        raise DiscussionError("unsupported_run_schema")
    if version == 2 and not tables.issuperset(_CATALOG):
        raise DiscussionError("unsupported_run_schema")
    return version == 2


def initialize_runs(conn):
    """Called under connect's BEGIN IMMEDIATE. No implicit commit via executescript."""
    if not conn.in_transaction:
        raise RuntimeError("discussion migration requires the writer lock")
    if run_schema_ready(conn):
        return
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    losses = {}
    if _SCHEMA in tables:
        # v1 accepted unscoped rooms. Their owner cannot be reconstructed.
        for table in _CATALOG:
            losses[table] = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    for statement in _DDL:
        conn.execute(statement)
    for table, version in ((_RUNS, 5), (_SCHEMA, 2)):
        if table in tables:
            conn.execute(f"UPDATE {table} SET version=?", (version,))
        else:
            conn.execute(f"CREATE TABLE {table} (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL)")
            conn.execute(f"INSERT INTO {table} VALUES(1,?)", (version,))
    for table, count in losses.items():
        logging.getLogger(__name__).warning("Discussion v2 cutover dropping %d rows from %s", count, table)


def open_runs(db_path, db_label: str, *, synchronous: str | None = "NORMAL") -> sqlite3.Connection:
    """One connection to the shared definition/run tables, the schema brought up under the writer lock.

    The definition and run stores (and the run store's FULL-durability model-claim writer) open through here,
    so the schema pair, the lock retries and the default durability are spelled once."""
    return connect(db_path, db_label=db_label, ready=run_schema_ready, initialize=initialize_runs,
                   lock_retries=4, synchronous=synchronous)
