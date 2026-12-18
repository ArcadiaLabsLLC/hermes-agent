"""Durable native room admission and command intents, beside hosted-room state.

Table and instance claims are acquired with the definition snapshot in ONE
SQLite write transaction. External effects (native session creation and room-log
appends) happen afterward and are replayable from these intents. This store does
not own model turns: hosted_room_driver and the native turn journal do.
"""
from __future__ import annotations

import base64
import hmac
import json
import secrets
import re
import sqlite3
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gateway.hosted_rooms_common import connect
from hermes_cli.sqlite_util import transaction

from agent_runtime.install_roots import get_hermes_head_home

from .definition_store import DefinitionStore
from .definitions import DefinitionError, ParticipantRef, identifier, revision
from .run_values import DiscussionError, encode, text, digest, member_id
from .run_schema import run_schema_ready, initialize_runs
from .run_records import read_run_record, advance_run, expect_run_revision, add_member, claim_table_member
from .run_admission import admit, table_admission, room_admission
from .room_definition import RoomSpec, execution_spec
from .member_schema import member_record
from .room_owner import require_room_owner, scoped_room_key

__layer__ = "stores"

MAX_CATALOG_MEMBERS = 128
MAX_PENDING_COMMANDS = 64
#: A run still holds its members until it ends or fails: ``owned`` and ``running_room_seats`` share it.
_RUNNING = "phase NOT IN ('ended','failed')"
_SEATED = ("SELECT DISTINCT m.instance_id FROM mc_discussion_members m JOIN mc_discussion_runs r ON r.run_id=m.run_id"
           " WHERE r." + _RUNNING + " AND m.status!='removed' AND m.install_id=? AND m.instance_id IS NOT NULL")


def running_room_seats(install_id: str, *, home: Path | None = None) -> frozenset[str] | None:
    """Instances of *install_id* holding a seat in a running room (RT-AGENT-INSTANCE-SAYS-WHEN-IT-SITS-IN-A-RUNNING-GROUP-CHAT).

    Read from the run tables in *home*'s ``state.db`` (the head home by default: where the serve keeps its
    discussions), read-only, so asking never creates a store. ``None`` when that home holds no discussion store.
    Running is ``owned``'s own phase rule; a seat is a member row not yet ``removed``."""
    db = (home if home is not None else get_hermes_head_home()) / "state.db"
    if not db.exists():
        return None
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)) as conn:
        if not run_schema_ready(conn):
            return None
        return frozenset(row[0] for row in conn.execute(_SEATED, (install_id,)))
COMMANDS = frozenset({"send", "stop", "end", "invite", "remove", "answer", "retry", "abandon", "respond"})


@dataclass(frozen=True, slots=True)
class _PhaseFence:
    """The commands a run in this phase still takes, and the refusal for every other one."""
    allows: frozenset[str]
    reason: str
    names_phase: bool


@dataclass(frozen=True, slots=True)
class _CommandMove:
    """The phase a recorded command moves its run to, and whether it cancels pending work first."""
    phase: str | None
    cancels_pending: bool


_NOT_EDITABLE = _PhaseFence(frozenset(), "run_not_editable", names_phase=True)
#: Phases absent here take every command.
_PHASE_FENCES: Mapping[str, _PhaseFence] = {
    "ended": _NOT_EDITABLE,
    "failed": _NOT_EDITABLE,
    "initializing": _PhaseFence(frozenset({"end"}), "run_not_editable", names_phase=True),
    "ending": _PhaseFence(frozenset({"end", "abandon"}), "run_ending", names_phase=False),
}
_STAYS = _CommandMove(None, cancels_pending=False)
#: Commands absent here leave the phase alone and cancel nothing.
_COMMAND_MOVES: Mapping[str, _CommandMove] = {
    "stop": _CommandMove("stopping", cancels_pending=True),
    "end": _CommandMove("ending", cancels_pending=True),
}


def _command_result(row, key, revision):
    if row is not None and row[0] == "member_model":
        return json.loads(row[3])
    operation, state, field = (None, "not_recorded", None) if row is None else row[:3]
    reason = None
    if state.startswith("failed:"):
        reason = state.removeprefix("failed:")
        if not re.fullmatch("[a-z][a-z0-9_]{0,79}", reason):
            reason = "operation_refused"
        state = "failed"
    elif row is not None and state not in {"pending", "done", "cancelled_by_stop"}:
        state = "unknown"
    return {"command_key": key, "operation": operation, "state": state,
            "reason": reason, "run_revision": revision, **({"field": field} if field else {})}


class RunStore:
    def __init__(self, definitions: DefinitionStore) -> None:
        self.definitions, self.db_path = definitions, definitions.db_path
        self._cursor_key = secrets.token_bytes(32)

    def connect(self) -> sqlite3.Connection:
        return connect(self.db_path, db_label="native-discussions", ready=run_schema_ready,
                       initialize=initialize_runs, lock_retries=4)

    def keep_wal(self) -> sqlite3.Connection:
        """An idle connection the caller holds for the store's life (RT-FLAKE-NATIVE-DISCUSSION-ROOM-DB-LOCKED).

        Every store op opens and closes its own connection, so each close was the LAST one: it checkpointed and
        deleted the WAL, and the next open re-created it, its first commit allocating blocks behind the
        filesystem journal (a 12.3 s NORMAL commit under a disk storm). One read leaves this connection's
        SHARED lock on the file for its life, so no op's close is the last; it holds no transaction, so
        checkpoints still run."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except BaseException:
            conn.close()
            raise
        return conn

    def get(self, run_id: str, workspace_id: str | None = None) -> dict[str, Any]:
        identifier(run_id, "run_id")
        with closing(self.connect()) as conn:
            return read_run_record(conn, run_id, workspace_id)

    def _cursor(self, binding, high, row):
        data = encode([binding, high, row["created_at"], row["run_id"]]).encode()
        signed = hmac.digest(self._cursor_key, data, "sha256") + data
        return base64.urlsafe_b64encode(signed).decode()

    def _seek(self, binding, after):
        if isinstance(after, str) and 0 < len(after) <= 1024:
            try:
                raw = base64.b64decode(after, altchars=b"-_", validate=True)
                signature, data = raw[:32], raw[32:]
                if (hmac.compare_digest(signature, hmac.digest(self._cursor_key, data, "sha256"))
                        and base64.urlsafe_b64encode(raw).decode() == after):
                    previous, high, created, last = json.loads(data)
                    if previous == binding:
                        return high, created, last
            except ValueError:
                pass
        raise DefinitionError("invalid_cursor", "after")

    def list(self, *, owner: str | None, install_id: str, workspaces: Mapping[str, str],
             workspace_id: str | None, limit: int, after: str | None) -> dict[str, Any]:
        """One indexed snapshot. Filter permissions before the visible lookahead."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise DefinitionError("invalid_limit", "limit")
        binding = digest({"v": 1, "owner": owner, "install": install_id,
                          "selector": workspace_id, "visible": sorted(workspaces)})
        filters = ["r.workspace_id IN (SELECT key FROM json_each(?))", "r.seq<=?"]
        args = [encode(workspaces)]
        if owner is not None:
            filters.insert(0, "r.owner_scope=?")
            args.insert(0, owner)
        with closing(self.connect()) as conn:
            conn.execute("BEGIN")
            if after is None:
                high = conn.execute("SELECT coalesce((SELECT seq FROM sqlite_sequence WHERE name='mc_discussion_runs'),0)").fetchone()[0]
                args.append(high)
            else:
                high, created, last = self._seek(binding, after)
                filters.append("(r.created_at,r.run_id)<(?,?)")
                args.extend([high, created, last])
            if workspace_id is not None:
                filters.append("r.workspace_id=?")
                args.append(workspace_id)
            sql = """SELECT r.run_id,r.workspace_id,r.table_id,r.topic,r.created_at,r.revision,r.phase,
                            h.next_seq-1 AS latest_seq
                     FROM mc_discussion_runs r
                     LEFT JOIN hosted_rooms h ON h.room_id=r.run_id
                     WHERE """ + " AND ".join(filters) + " ORDER BY r.created_at DESC,r.run_id DESC LIMIT ?"
            rows = conn.execute(sql, (*args, limit + 1)).fetchall()
        cursor = self._cursor(binding, high, rows[limit-1]) if len(rows) > limit else None
        return {"runs": [dict(row, workspace_name=workspaces[row["workspace_id"]]) for row in rows[:limit]],
                "next_cursor": cursor}

    def claimed_instances(self) -> set[tuple[str, str]]:
        with closing(self.connect()) as conn:
            return {(r[0], r[1]) for r in conn.execute(
                "SELECT install_id,instance_id FROM mc_discussion_instance_claims")}

    def owned(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            ids = conn.execute("SELECT run_id FROM mc_discussion_runs WHERE " + _RUNNING + " ORDER BY created_at").fetchall()
            return [read_run_record(conn, row[0]) for row in ids]

    def begin(self, workspace_id: str, table_id: str, *, expect_revision: int, key: str, topic: str,
              actor_id: str, resolve: Callable[[ParticipantRef, str], Mapping[str, Any]],
              access) -> dict[str, Any]:
        access.require(workspace_id, write=True)
        client_scope = access.owner
        expected = revision(expect_revision, minimum=1)
        key = scoped_room_key(key, client_scope)
        return admit(self.connect, workspace_id, owner=client_scope, key=key, topic=topic, actor_id=actor_id,
            identity={"table_id": table_id, "expect_revision": expected},
            load=lambda conn: table_admission(conn, workspace_id, table_id, expected, access), resolve=resolve)

    def begin_room(self, workspace_id: str, spec: RoomSpec, *, key: str, topic: str,
                   actor_id: str, resolve: Callable[[ParticipantRef, str], Mapping[str, Any]],
                   client_scope: str) -> dict[str, Any]:
        key = scoped_room_key(key, client_scope)
        admission = room_admission(spec)
        return admit(self.connect, workspace_id, owner=client_scope, key=key, topic=topic, actor_id=actor_id,
            identity=admission.initial, load=lambda _conn: admission, resolve=resolve, allow_empty_topic=True)

    def activate(self, run_id: str) -> None:
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            if run["phase"] == "initializing":
                conn.execute("UPDATE mc_discussion_members SET status='active' WHERE run_id=? AND status='joining'", (run_id,))
                advance_run(conn, run, phase="open")

    def members(self, run_id: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            return [member_record(row) for row in conn.execute("SELECT * FROM mc_discussion_members WHERE run_id=? ORDER BY ordinal", (run_id,))]

    def request(self, run_id: str, workspace_id: str, *, key: str, operation: str,
                expect_revision: int, body: Mapping[str, Any], client_scope: str | None = None,
                account_access: bool = True) -> bool:
        """Record a replayable command. False means the identical intent exists."""
        identifier(key, "idempotency_key")
        if operation not in COMMANDS:
            raise DiscussionError("unknown_command")
        command_digest = digest({"operation": operation, "body": body})
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id, workspace_id)
            require_room_owner(run, client_scope, account_access=account_access)
            old = conn.execute("SELECT digest FROM mc_discussion_commands WHERE run_id=? AND command_key=?", (run_id, key)).fetchone()
            if old is not None:
                if old[0] != command_digest:
                    raise DiscussionError("idempotency_conflict")
                return False
            expect_run_revision(run, expect_revision)
            if operation not in {"stop", "end"} and self._model_busy(conn, run_id):
                raise DiscussionError("conversation_busy")
            fence = _PHASE_FENCES.get(run["phase"])
            if fence is not None and operation not in fence.allows:
                raise DiscussionError(fence.reason, **({"phase": run["phase"]} if fence.names_phase else {}))
            count = conn.execute("SELECT COUNT(*) FROM mc_discussion_commands WHERE run_id=? AND state='pending'", (run_id,)).fetchone()[0]
            if count >= MAX_PENDING_COMMANDS:
                raise DiscussionError("command_queue_full")
            if conn.execute("SELECT COUNT(*) FROM mc_discussion_commands WHERE run_id=?", (run_id,)).fetchone()[0] >= 10000:
                raise DiscussionError("command_history_limit")
            move = _COMMAND_MOVES.get(operation, _STAYS)
            if move.cancels_pending:
                conn.execute("""UPDATE mc_discussion_commands SET state='cancelled_by_stop'
                    WHERE run_id=? AND state='pending' AND operation IN ('send','invite','answer','retry','respond')""", (run_id,))
            conn.execute("INSERT INTO mc_discussion_commands VALUES(?,?,?,?,?,'pending',?)",
                         (run_id, key, operation, command_digest, encode(body), time.time()))
            advance_run(conn, run, phase=move.phase)
            return True

    def stop_revoked(self, run):
        """Stop under the writer even when the user command queue is full."""
        rid = run["run_id"]
        with transaction(self.connect(), immediate=True) as conn:
            live = read_run_record(conn, rid, run["workspace_id"])
            require_room_owner(live, run["owner_scope"])
            if live["phase"] != "open":
                return
            conn.execute("""UPDATE mc_discussion_commands SET state='cancelled_by_stop'
                WHERE run_id=? AND state='pending' AND operation IN ('send','invite','answer','retry','respond')""", (rid,))
            conn.execute("""INSERT INTO mc_discussion_commands VALUES(?,?,'stop',?,'{}','pending',?)""",
                         (rid, "revoked-" + secrets.token_hex(16), digest({"revoked": True}), time.time()))
            advance_run(conn, live, phase="stopping")

    def pending(self, run_id: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            result = []
            for row in conn.execute("SELECT * FROM mc_discussion_commands WHERE run_id=? AND state='pending' ORDER BY created_at,command_key", (run_id,)):
                item = dict(row)
                item["body"] = json.loads(item["body"])
                result.append(item)
            return result

    @staticmethod
    def _model_receipt(conn, run_id, key, signature):
        row = conn.execute("""SELECT operation,digest,state,body FROM mc_discussion_commands
            WHERE run_id=? AND command_key=?""", (run_id, key)).fetchone()
        if row is None:
            return None
        if row["operation"] != "member_model" or row["digest"] != signature:
            raise DiscussionError("idempotency_conflict")
        return json.loads(row["body"])["receipt"]

    def model_receipt(self, run_id, key, signature):
        with closing(self.connect()) as conn:
            return self._model_receipt(conn, run_id, key, signature)

    @staticmethod
    def _model_busy(conn, run_id):
        return conn.execute("""SELECT 1 FROM mc_discussion_commands WHERE run_id=?
            AND operation='member_model' AND state='unknown' LIMIT 1""", (run_id,)).fetchone() is not None

    def _model_writer(self):
        # A durable claim must precede the independent model effect. Only
        # these two short G9 transactions opt into the receipt durability floor.
        return connect(self.db_path, db_label="discussion-model-claim", ready=run_schema_ready,
                       initialize=initialize_runs, lock_retries=4, synchronous="FULL")

    def claim_model(self, params, member, signature, placement):
        """Reserve the G9 key before crossing the effect boundary. Never enqueue a model write."""
        rid, key = params["run_id"], params["idempotency_key"]
        with transaction(self._model_writer(), immediate=True) as conn:
            run = read_run_record(conn, rid, params["workspace_id"])
            require_room_owner(run, params["client_scope"])
            prior = self._model_receipt(conn, rid, key, signature)
            if prior:
                return prior
            expect_run_revision(run, params["expect_revision"])
            if run["phase"] not in {"open", "paused"}:
                raise DiscussionError("run_not_editable")
            current = conn.execute("""SELECT * FROM mc_discussion_members
                WHERE run_id=? AND member_id=? AND status='active'""", (rid, member["member_id"])).fetchone()
            if current is None or member_record(current) != member:
                raise DiscussionError("member_not_found")
            if self._model_busy(conn, rid) or conn.execute(
                    "SELECT 1 FROM mc_discussion_commands WHERE run_id=? AND state='pending'", (rid,)).fetchone():
                raise DiscussionError("conversation_busy")
            if conn.execute("SELECT count(*) FROM mc_discussion_commands WHERE run_id=?", (rid,)).fetchone()[0] >= 10000:
                raise DiscussionError("command_history_limit")
            receipt = dict(operation="member_model", command_key=key, state="unknown", reason=None,
                           run_revision=run["revision"]+1)
            advance_run(conn, run)
            conn.execute("INSERT INTO mc_discussion_commands VALUES(?,?,'member_model',?,?,'unknown',?)",
                         (rid, key, signature, encode(dict(member=member, placement=placement, receipt=receipt)), time.time()))
        return None

    def finish_model(self, run_id, key, signature):
        with transaction(self._model_writer(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            receipt = self._model_receipt(conn, run_id, key, signature)
            receipt.update(state="done", run_revision=run["revision"]+1)
            updated = conn.execute("""UPDATE mc_discussion_commands SET state='done',
                body=json_set(body,'$.receipt',json(?)) WHERE run_id=? AND command_key=? AND state='unknown'""",
                (encode(receipt), run_id, key))
            if updated.rowcount != 1:
                raise DiscussionError("operation_outcome_unknown")
            advance_run(conn, run)
        return receipt

    def claim_response(self, run_id: str, key: str) -> bool:
        """Only the winner may touch the volatile approval. A crash leaves no replayable work."""
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            changed = conn.execute("""UPDATE mc_discussion_commands SET state='unknown'
                WHERE run_id=? AND command_key=? AND operation='respond' AND state='pending'""",
                (run_id, key)).rowcount
            if changed:
                advance_run(conn, run)
            return bool(changed)

    def finish_command(self, run_id: str, key: str, *, phase: str | None = None, error: str | None = None,
                       attempted: bool = False, field: str | None = None) -> None:
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            changed = conn.execute("UPDATE mc_discussion_commands SET state=? WHERE run_id=? AND command_key=? AND state=?",
                                   ("failed:" + error if error else "done", run_id, key,
                                    "unknown" if attempted else "pending")).rowcount
            if changed:
                if field:
                    conn.execute("""UPDATE mc_discussion_commands SET body=json_set(body,'$.refused_field',?)
                        WHERE run_id=? AND command_key=?""", (field, run_id, key))
                advance_run(conn, run, phase=phase if run["phase"] not in {"ending", "ended", "failed"} else None)
                conn.execute("UPDATE mc_discussion_runs SET error=? WHERE run_id=?", (error, run_id))

    def join(self, run_id: str, item: Mapping[str, Any]) -> dict[str, Any]:
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            ref = ParticipantRef.parse({k: item[k] for k in ("install_id", "instance_id")})
            existing = conn.execute("SELECT * FROM mc_discussion_members WHERE run_id=? AND member_id=?", (run_id, member_id(ref))).fetchone()
            if existing is not None:
                if existing["status"] != "removed":
                    return dict(existing)
                # A re-invitation keeps the room session and immutable member identity.
                if any(existing[k] != item[k] for k in ("persona_id", "profile")):
                    raise DiscussionError("profile_binding_changed")
                claim_table_member(conn, run_id, ref)
                used = {row[0] for row in conn.execute("SELECT seat FROM mc_discussion_members WHERE run_id=? AND status!='removed'", (run_id,))}
                free = next((i for i in range(execution_spec(run).capacity) if i not in used), None)
                if free is None:
                    raise DiscussionError("capacity_exceeded")
                conn.execute("UPDATE mc_discussion_members SET status='joining',seat=? WHERE run_id=? AND member_id=?", (free, run_id, member_id(ref)))
            else:
                rows = conn.execute("SELECT seat,status FROM mc_discussion_members WHERE run_id=?", (run_id,)).fetchall()
                if len(rows) >= MAX_CATALOG_MEMBERS:
                    raise DiscussionError("member_history_limit")
                used = {row["seat"] for row in rows if row["status"] != "removed"}
                free = next((i for i in range(execution_spec(run).capacity) if i not in used), None)
                if free is None:
                    raise DiscussionError("capacity_exceeded")
                add_member(conn, run_id, item, ordinal=len(rows), seat=free)
            return dict(conn.execute("SELECT * FROM mc_discussion_members WHERE run_id=? AND member_id=?", (run_id, member_id(ref))).fetchone())

    def set_member_status(self, run_id: str, mid: str, status: str) -> None:
        if status not in {"active", "removing", "removed"}:
            raise DiscussionError("invalid_member_status")
        with transaction(self.connect(), immediate=True) as conn:
            row = conn.execute("SELECT * FROM mc_discussion_members WHERE run_id=? AND member_id=?", (run_id, mid)).fetchone()
            if row is None:
                raise DiscussionError("member_not_found")
            if row["status"] == status:
                return
            conn.execute("UPDATE mc_discussion_members SET status=? WHERE run_id=? AND member_id=?", (status, run_id, mid))
            if status == "removed":
                conn.execute("DELETE FROM mc_discussion_instance_claims WHERE run_id=? AND install_id=? AND instance_id=?",
                             (run_id, row["install_id"], row["instance_id"]))
            advance_run(conn, read_run_record(conn, run_id))

    def report_error(self, run_id: str, reason: str) -> None:
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            if run.get("error") != reason:
                conn.execute("UPDATE mc_discussion_runs SET error=? WHERE run_id=?", (reason, run_id))
                advance_run(conn, run)

    def with_error(self, phase: str, reason: str) -> list[dict[str, Any]]:
        """Runs in ``phase`` whose error is ``reason`` (a start-up sweep's mark)."""
        with closing(self.connect()) as conn:
            ids = conn.execute("SELECT run_id FROM mc_discussion_runs WHERE phase=? AND error=? ORDER BY created_at",
                               (phase, reason)).fetchall()
            return [read_run_record(conn, row[0]) for row in ids]

    def replace_error(self, run_id: str, old: str, new: str | None) -> None:
        """Swap the error ``old`` for ``new`` (``None`` clears it); any other error stays."""
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            if run.get("error") == old and old != new:
                conn.execute("UPDATE mc_discussion_runs SET error=? WHERE run_id=?", (new, run_id))
                advance_run(conn, run)

    def detail(self, workspace_id: str, run_id: str, *, command_key: str | None,
               client_scope: str | None, account_access: bool) -> dict[str, Any]:
        """Authorize, read the watermark and look up the exact receipt in one SQLite snapshot."""
        identifier(run_id, "run_id")
        with transaction(self.connect()) as conn:
            conn.execute("BEGIN")
            run = read_run_record(conn, run_id, workspace_id)
            require_room_owner(run, client_scope, account_access=account_access)
            detail = {"run": run, "commands": self._recent(conn, run_id)}
            if command_key is not None:
                row = conn.execute("""SELECT operation,state,json_extract(body,'$.refused_field'),json_extract(body,'$.receipt') FROM mc_discussion_commands
                    WHERE run_id=? AND command_key=?""", (run_id, command_key)).fetchone()
                detail["command_result"] = _command_result(row, command_key, run["revision"])
            return detail

    @staticmethod
    def _recent(conn, run_id):
        return [dict(row) for row in conn.execute("""SELECT command_key,operation,state,created_at
            FROM mc_discussion_commands WHERE run_id=? ORDER BY created_at DESC LIMIT 64""", (run_id,))]

    def commands(self, run_id: str) -> list[dict[str, Any]]:
        with closing(self.connect()) as conn:
            return self._recent(conn, run_id)

    def end(self, run_id: str) -> None:
        """Only the service calls this AFTER proving no attempt remains alive."""
        with transaction(self.connect(), immediate=True) as conn:
            run = read_run_record(conn, run_id)
            if run["phase"] == "ended":
                return
            if run["phase"] != "ending":
                raise DiscussionError("end_not_requested")
            conn.execute("DELETE FROM mc_discussion_table_claims WHERE run_id=?", (run_id,))
            conn.execute("DELETE FROM mc_discussion_instance_claims WHERE run_id=?", (run_id,))
            advance_run(conn, run, phase="ended")
