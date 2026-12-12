"""Durable route and dispatch receipts, never a second transcript store."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

from hermes_cli.sqlite_util import open_db, transaction

from agent_runtime.chats.sessions.conversations.model import (UNSETTLED, ConversationError, ConversationRoute,
                    ConversationScope, ConversationRefusal, TurnReceipt, TurnState, canonical_json_digest, conversation_route_id)

__layer__ = "stores"


class ConversationStore:
    def __init__(self, path: Path):
        self.path = path
        with transaction(self.connect(), immediate=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS conversation_routes (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, profile TEXT NOT NULL,
                cwd TEXT NOT NULL, home TEXT NOT NULL, native_id TEXT NOT NULL DEFAULT '',
                worker_pid INTEGER NOT NULL DEFAULT 0, worker_created REAL NOT NULL DEFAULT 0)""")
            db.execute("""CREATE TABLE IF NOT EXISTS conversation_turns (
                conversation_id TEXT NOT NULL, turn_id TEXT NOT NULL,
                digest TEXT NOT NULL, state TEXT NOT NULL,
                PRIMARY KEY(conversation_id,turn_id))""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(conversation_turns)")}
            for name, declaration in (("execution_id", "TEXT NOT NULL DEFAULT ''"),
                                      ("cancel_requested", "INTEGER NOT NULL DEFAULT 0")):
                if name not in columns:
                    db.execute(f"ALTER TABLE conversation_turns ADD COLUMN {name} {declaration}")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS conversation_unsettled
                ON conversation_turns(conversation_id)
                WHERE state IN ('dispatching','running','unknown')""")
            db.execute("""CREATE INDEX IF NOT EXISTS conversation_execution
                ON conversation_turns(conversation_id,execution_id)""")
            db.execute("""CREATE TABLE IF NOT EXISTS conversation_migrations (
                conversation_id TEXT PRIMARY KEY, persona_id TEXT NOT NULL,
                persona_instance_id TEXT NOT NULL)""")

    def connect(self):
        return open_db(self.path, db_label="native conversation receipts", synchronous_full=True)

    def recover(self) -> None:
        """Only the serve that owns the root calls this: a turn left dispatching or running reads unknown."""
        with transaction(self.connect(), immediate=True) as db:
            db.execute("UPDATE conversation_turns SET state='unknown' WHERE state IN ('dispatching','running')")

    def reserve(self, scope: ConversationScope, key: str, cwd: str, home: str) -> tuple[ConversationRoute, bool]:
        rid = conversation_route_id(scope, key)
        with transaction(self.connect(), immediate=True) as db:
            row = db.execute("SELECT * FROM conversation_routes WHERE id=?", (rid,)).fetchone()
            if row is not None:
                if (row["cwd"], row["home"]) != (cwd, home):
                    raise ConversationError(ConversationRefusal.CONFLICT)
                return ConversationRoute(**dict(row)), False
            db.execute("INSERT INTO conversation_routes(id,owner,profile,cwd,home) VALUES(?,?,?,?,?)",
                       (rid, scope.key, scope.profile, cwd, home))
        return ConversationRoute(rid, scope.key, scope.profile, cwd, home, ""), True

    def get(self, conversation_id: str, scope: ConversationScope) -> ConversationRoute:
        route = self.find_route(conversation_id, scope)
        if route is None:
            raise ConversationError(ConversationRefusal.UNAVAILABLE)
        return route

    def find_route(self, conversation_id: str, scope: ConversationScope) -> ConversationRoute | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM conversation_routes WHERE id=?", (conversation_id,)).fetchone()
        if row is None:
            return None
        if row["owner"] != scope.key:
            raise ConversationError(ConversationRefusal.UNAVAILABLE)
        return ConversationRoute(**dict(row))

    def has_turns(self, route: ConversationRoute) -> bool:
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM conversation_turns WHERE conversation_id=? LIMIT 1",
                              (route.id,)).fetchone() is not None

    def turn_receipts(self, route: ConversationRoute) -> list[dict]:
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(
                "SELECT turn_id,state,cancel_requested FROM conversation_turns WHERE conversation_id=? ORDER BY rowid",
                (route.id,)).fetchall()]

    def unsettled(self) -> list[TurnReceipt]:
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT t.* FROM conversation_turns t WHERE state IN (?,?,?)
                AND NOT EXISTS (SELECT 1 FROM conversation_migrations m WHERE m.conversation_id=t.conversation_id)""",
                              UNSETTLED).fetchall()
        return [_receipt(row) for row in rows]

    def routes(self) -> list[ConversationRoute]:
        """Every route, id order — the chat-folder move's enumeration (it reads no scope)."""
        with closing(self.connect()) as db:
            return [ConversationRoute(**dict(row))
                    for row in db.execute("SELECT * FROM conversation_routes ORDER BY id").fetchall()]

    def rewrite_cwd(self, conversation_id: str, *, old: str, new: str) -> None:
        """Compare-and-set the route's folder; a route whose cwd moved meanwhile is a conflict."""
        with transaction(self.connect(), immediate=True) as db:
            if db.execute("UPDATE conversation_routes SET cwd=? WHERE id=? AND cwd=?",
                          (new, conversation_id, old)).rowcount != 1:
                raise ConversationError(ConversationRefusal.CONFLICT)

    def delete_route(self, conversation_id: str) -> None:
        """Drop a migrated route and its turn receipts; the migration fence stays."""
        with transaction(self.connect(), immediate=True) as db:
            if db.execute("SELECT 1 FROM conversation_migrations WHERE conversation_id=?",
                          (conversation_id,)).fetchone() is None:
                raise ConversationError(ConversationRefusal.CONFLICT)
            db.execute("DELETE FROM conversation_turns WHERE conversation_id=?", (conversation_id,))
            db.execute("DELETE FROM conversation_routes WHERE id=?", (conversation_id,))

    def migration_target(self, route: ConversationRoute) -> tuple[str, str] | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT persona_id,persona_instance_id FROM conversation_migrations "
                             "WHERE conversation_id=?", (route.id,)).fetchone()
        return tuple(row) if row is not None else None

    def reserve_migration(self, route: ConversationRoute, persona_id: str, instance_id: str) -> None:
        """Fence old sends durably before importing; retries cannot retarget the route."""
        with transaction(self.connect(), immediate=True) as db:
            prior = db.execute("SELECT persona_id,persona_instance_id FROM conversation_migrations "
                               "WHERE conversation_id=?", (route.id,)).fetchone()
            if prior is not None:
                if tuple(prior) != (persona_id, instance_id):
                    raise ConversationError(ConversationRefusal.CONFLICT)
                return
            # UNKNOWN is preserved after the caller proves its worker is gone.
            # A new dispatch racing the snapshot must still refuse this fence.
            if db.execute("SELECT 1 FROM conversation_turns WHERE conversation_id=? AND state IN (?,?)",
                          (route.id, TurnState.DISPATCHING, TurnState.RUNNING)).fetchone():
                raise ConversationError(ConversationRefusal.UNKNOWN)
            db.execute("INSERT INTO conversation_migrations VALUES(?,?,?)", (route.id, persona_id, instance_id))


def _receipt(row) -> TurnReceipt:
    return TurnReceipt(row["conversation_id"], row["turn_id"], row["digest"], TurnState(row["state"]),
                       row["execution_id"], bool(row["cancel_requested"]))
