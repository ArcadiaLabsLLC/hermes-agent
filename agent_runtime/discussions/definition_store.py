"""Revision-checked, install-local table/preset definitions in an explicit DB.

No implicit HERMES_HOME lookup, global connection, worker or model execution.
This is authoring persistence, NOT room admission: the room service fences
edits/deletes against active runs inside this same write transaction. The
``runtime.discussion.table.*`` and ``preset.*`` methods registered by
``agent_runtime.discussions.rpc`` reach this store only through that service.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from gateway.hosted_rooms_common import connect
from hermes_cli.sqlite_util import transaction

from .definitions import (
    MAX_REVISION, Configuration, DefinitionError, PresetSpec, TableSpec,
    apply_preset, fields, identifier, revision, plan_seats,
)
from .run_schema import run_schema_ready, initialize_runs
from .run_values import DiscussionError, digest, encode

__layer__ = "stores"

_PARSERS = {"table": TableSpec.parse, "preset": PresetSpec.parse}


class DefinitionKind(StrEnum):
    TABLE = "table"
    PRESET = "preset"


@dataclass(frozen=True, slots=True)
class PresetOrigin:
    """The loaded revision, retained even after rename/update/delete of its source.

    This configuration is an edit baseline, not a second writable preset. It
    makes Revert and Modified deterministic while other consoles edit the source.
    """
    preset_id: str
    revision: int
    configuration: Configuration

    def to_dict(self) -> dict[str, Any]:
        return {"preset_id": self.preset_id, "revision": self.revision,
                "configuration": self.configuration.to_dict()}

    @classmethod
    def parse(cls, value: Any) -> PresetOrigin:
        value = fields(value, {"preset_id", "revision", "configuration"}, field="preset_origin")
        return cls(identifier(value["preset_id"], "preset_id"),
                   revision(value["revision"], "preset_revision", minimum=1),
                   Configuration.parse(value["configuration"]))


@dataclass(frozen=True, slots=True)
class DefinitionRecord:
    kind: DefinitionKind
    workspace_id: str
    definition_id: str
    revision: int
    spec: TableSpec | PresetSpec
    preset_origin: PresetOrigin | None = None

    @property
    def preset_modified(self) -> bool:
        return self.preset_origin is not None and self.spec.configuration != self.preset_origin.configuration

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind.value, "workspace_id": self.workspace_id, "definition_id": self.definition_id,
                "revision": self.revision, "spec": self.spec.to_dict(),
                "preset_origin": self.preset_origin.to_dict() if self.preset_origin is not None else None,
                "preset_modified": self.preset_modified}


@dataclass(frozen=True, slots=True)
class DefinitionPage:
    records: tuple[DefinitionRecord, ...]
    next_cursor: str | None
    definition_seq: int


@dataclass(frozen=True, slots=True)
class DefinitionAccess:
    """One admission by the authenticated console and workspace owners."""
    install_id: str
    owner: str
    workspace_id: str
    write: bool
    current: Callable[[], bool]

    def require(self, workspace, *, write=False):
        from agent_runtime.chats import client_scope, ConversationOwnerError
        try:
            if (self.workspace_id == workspace and client_scope(self.owner) and self.install_id
                    and (not write or self.write) and self.current()):
                return
        except ConversationOwnerError as exc:
            raise DiscussionError("scope_denied") from exc
        raise DiscussionError("scope_denied")

    @property
    def partition(self):
        return self.owner, self.workspace_id


def definition_key(access, kind, workspace, target):
    access.require(workspace)
    try:
        kind = DefinitionKind(kind)
    except (TypeError, ValueError) as exc:
        raise DefinitionError("invalid_kind", "kind") from exc
    return (kind.value, *access.partition, identifier(target, kind.value + "_id"))


def _raw(conn, key):
    return conn.execute("""SELECT * FROM mc_discussion_definitions
        WHERE kind=? AND owner_scope=? AND workspace_id=? AND definition_id=?""", key).fetchone()


def _record(row: sqlite3.Row) -> DefinitionRecord:
    if row["deleted"]:
        raise DefinitionError("definition_deleted", row["kind"] + "_id", current_revision=row["revision"])
    try:
        kind = DefinitionKind(row["kind"])
        origin = PresetOrigin.parse(json.loads(row["preset_origin"])) if row["preset_origin"] is not None else None
        if origin is not None and kind != DefinitionKind.TABLE:
            raise DefinitionError("invalid_origin", "preset_origin")
        return DefinitionRecord(kind, identifier(row["workspace_id"], "workspace_id"),
                                identifier(row["definition_id"], "definition_id"),
                                revision(row["revision"], "revision", minimum=1),
                                _PARSERS[kind.value](json.loads(row["document"])), origin)
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        # Corruption is not an empty roster/table list; fail visibly.
        raise DefinitionError("corrupt_definition", "definition_id") from exc


def required_definition(conn: sqlite3.Connection, key: tuple[str, ...]) -> DefinitionRecord:
    row = _raw(conn, key)
    if row is None:
        raise DefinitionError("definition_not_found", key[0] + "_id")
    return _record(row)


def expect_definition_revision(record: DefinitionRecord, expected: int) -> None:
    if record.revision != expected:
        raise DefinitionError("stale_revision", "expect_revision", current_revision=record.revision)


def _next_revision(current: int) -> int:
    if current >= MAX_REVISION:
        raise DefinitionError("revision_exhausted", "revision")
    return current + 1


def project_record(record):
    data = record.to_dict()
    if record.kind == DefinitionKind.TABLE:
        data["seat_plan"] = plan_seats(record.spec).to_dict()
    return data


def _latest(conn, access):
    return conn.execute("""SELECT coalesce(max(definition_seq),0) FROM mc_discussion_edits
        WHERE owner_scope=? AND workspace_id=?""", access.partition).fetchone()[0]


def _save(conn, access, current, params):
    return params["spec"], current.preset_origin if current else None


def _custom(conn, access, current, params):
    return current.spec, None


def _revert_loaded_preset(conn, access, current, params):
    origin = current.preset_origin
    if origin is None:
        raise DefinitionError("no_loaded_preset", "table_id")
    return TableSpec.parse(replace(current.spec, configuration=origin.configuration).to_dict()), origin


def _load_table_preset(conn, access, current, params):
    key = definition_key(access, "preset", current.workspace_id, params["preset_id"])
    preset = required_definition(conn, key)
    if preset.revision != params["expect_preset_revision"]:
        raise DefinitionError("stale_revision", "expect_preset_revision", current_revision=preset.revision)
    return (apply_preset(current.spec, preset.spec),
            PresetOrigin(preset.definition_id, preset.revision, preset.spec.configuration))


_EDIT = {"save": _save, "custom": _custom, "revert": _revert_loaded_preset, "load_preset": _load_table_preset}


def _prepare_definition_edit(kind, action, raw):
    params = dict(raw)
    params["expect_revision"] = revision(params["expect_revision"], minimum=0 if action == "save" else 1)
    if action == "load_preset":
        params["expect_preset_revision"] = revision(params["expect_preset_revision"], "expect_preset_revision", minimum=1)
        identifier(params["preset_id"], "preset_id")
    if action == "save":
        spec = params["spec"]
        params["spec"] = _PARSERS[kind](spec.to_dict() if isinstance(spec, (PresetSpec, TableSpec)) else spec)
    return params


def _commit_definition(conn, access, key, action, params):
    kind, owner, workspace, target = key
    expected = params["expect_revision"]
    row = _raw(conn, key)
    if row is None and expected:
        raise DefinitionError("definition_not_found", kind + "_id")
    if row is not None and row["revision"] != expected:
        raise DefinitionError("stale_revision", "expect_revision", current_revision=row["revision"])
    current = _record(row) if row else None
    if kind == DefinitionKind.TABLE and conn.execute(
            "SELECT 1 FROM mc_discussion_table_claims WHERE owner_scope=? AND workspace_id=? AND table_id=?",
            (owner, workspace, target)).fetchone():
        raise DefinitionError("table_busy", "table_id")
    new = _next_revision(expected)
    identity = dict(kind=kind, definition_id=target, workspace_id=workspace, revision=new)
    if action == "delete":
        changed = conn.execute("""UPDATE mc_discussion_definitions SET deleted=1,revision=?
            WHERE kind=? AND owner_scope=? AND workspace_id=? AND definition_id=? AND revision=? AND deleted=0""",
            (new, *key, expected))
        result = {"deleted": identity}
    else:
        spec, origin = _EDIT[action](conn, access, current, params)
        document = encode(spec.to_dict())
        baseline = encode(origin.to_dict()) if origin else None
        changed = conn.execute("""INSERT INTO mc_discussion_definitions
            (kind,owner_scope,workspace_id,definition_id,revision,document,preset_origin)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(kind,owner_scope,workspace_id,definition_id)
            DO UPDATE SET revision=excluded.revision,document=excluded.document,preset_origin=excluded.preset_origin
            WHERE revision=? AND deleted=0""", (*key, new, document, baseline, expected))
        result = {"record": project_record(DefinitionRecord(DefinitionKind(kind), workspace, target, new, spec, origin))}
    if changed.rowcount != 1:
        raise DiscussionError("storage_unavailable")
    return result, dict(identity, deleted=action == "delete")


class DefinitionStore:
    """Small per-operation connections using the repository's shared SQLite stack.

    Construct with the runtime's explicitly captured absolute database path.
    Schema initialization happens on first operation, never at import/construction.
    The owning service must not accept this path from an untrusted RPC request.
    """

    def __init__(self, db_path: Path | str) -> None:
        path = Path(db_path)
        if not path.is_absolute() or ".." in path.parts:
            raise DefinitionError("absolute_database_path_required", "db_path")
        self._db_path = path

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        return connect(self._db_path, db_label="discussion-definitions", ready=run_schema_ready,
                       initialize=initialize_runs, lock_retries=4)

    def get(self, access, kind, workspace_id, definition_id):
        key = definition_key(access, kind, workspace_id, definition_id)
        with closing(self._connect()) as conn:
            record = required_definition(conn, key)
            access.require(workspace_id)
            return record

    def list(self, access, kind, workspace_id, *, limit=50, after=None):
        prefix = definition_key(access, kind, workspace_id, "list")[:-1]
        if type(limit) is not int or not 1 <= limit <= 100:
            raise DefinitionError("invalid_limit", "limit")
        cursor = identifier(after, "after") if after is not None else ""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            rows = conn.execute("""SELECT * FROM mc_discussion_definitions
                WHERE kind=? AND owner_scope=? AND workspace_id=? AND deleted=0 AND definition_id>?
                ORDER BY definition_id LIMIT ?""", (*prefix, cursor, limit+1)).fetchall()
            records = tuple(_record(row) for row in rows[:limit])
            access.require(workspace_id)
            return DefinitionPage(records, records[-1].definition_id if len(rows) > limit else None, _latest(conn, access))

    def watermark(self):
        with closing(self._connect()) as conn:
            return conn.execute("SELECT coalesce(max(event_id),0) FROM mc_discussion_edits").fetchone()[0]

    def changes(self, after):
        """Internal fan-out only. Owners are filter facts, never wire fields."""
        with closing(self._connect()) as conn:
            return conn.execute("""SELECT event_id,owner_scope,workspace_id,notice FROM mc_discussion_edits
                WHERE event_id>? ORDER BY event_id LIMIT 128""", (after,)).fetchall()

    def sequence(self, access):
        access.require(access.workspace_id)
        with closing(self._connect()) as conn:
            return _latest(conn, access)

    def edit(self, access, kind, action, raw):
        workspace = identifier(raw["workspace_id"], "workspace_id")
        access.require(workspace, write=True)
        key = definition_key(access, kind, workspace, raw[kind + "_id"])
        edit_key = identifier(raw["idempotency_key"], "idempotency_key")
        params = _prepare_definition_edit(kind, action, raw)
        intent = digest({"key": key, "action": action, "expected": params["expect_revision"],
                         "source": params.get("preset_id"), "source_revision": params.get("expect_preset_revision"),
                         "spec": params["spec"].to_dict() if "spec" in params else None})
        with closing(self._connect()) as conn:
            # Only the edit receipt writer pays for WAL fsync.
            conn.execute("PRAGMA synchronous=FULL")
            return self._journal(conn, access, workspace, key, action, params, edit_key, intent)

    def _journal(self, conn, access, workspace, key, action, params, edit_key, intent):
        with transaction(conn, immediate=True):
            access.require(workspace, write=True)
            prior = conn.execute("""SELECT intent,outcome FROM mc_discussion_edits
                WHERE owner_scope=? AND workspace_id=? AND edit_key=?""",
                (*access.partition, edit_key)).fetchone()
            if prior is not None:
                if prior["intent"] != intent:
                    raise DefinitionError("idempotency_conflict", "idempotency_key")
                return json.loads(prior["outcome"]), None
            seq = _next_revision(_latest(conn, access))
            # Reserve the intent before the effect. No incomplete receipt can commit.
            conn.execute("INSERT INTO mc_discussion_edits VALUES(NULL,?,?,?,?,?,'','')",
                         (*access.partition, edit_key, intent, seq))
            result, notice = _commit_definition(conn, access, key, action, params)
            notice["definition_seq"] = seq
            outcome = encode(result)
            if len(outcome.encode()) > 262144:
                raise DiscussionError("response_too_large")
            saved = conn.execute("""UPDATE mc_discussion_edits SET outcome=?,notice=?
                WHERE owner_scope=? AND workspace_id=? AND edit_key=?""",
                (outcome, encode(notice), *access.partition, edit_key))
            if saved.rowcount != 1:
                raise DiscussionError("storage_unavailable")
            access.require(workspace, write=True)
        return result, notice
