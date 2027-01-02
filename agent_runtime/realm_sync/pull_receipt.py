"""One install-private last-taken pull, independent of status cache and clone lifecycle."""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from utils import atomic_write_bytes
from agent_runtime.realm_git import seal, state_path
from agent_runtime.realm_kit import RealmSyncError

__layer__ = "lanes"

_LIMIT = 1024 * 1024


def _identity(realm):
    from agent_runtime.realm_sync.realm_scope import binding, install

    installation = install()
    return (installation, realm.id, binding(realm, installation)["binding_revision"])


def _load_pull_receipt(realm):
    path = state_path(realm.id, "pull")
    try:
        with path.open("rb") as stream:
            data = stream.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise ValueError
            raw = json.loads(data)
        identity = _identity(realm)
        payload = raw["payload"]
        if raw["stamp"] != seal("receipt", identity, payload):
            raise ValueError
        return payload
    except FileNotFoundError:
        return {"sequence": 0, "value": {"state": "unknown", "reason": "no_receipt"}}
    except (OSError, ValueError, TypeError, KeyError, RealmSyncError):
        return {"sequence": 0, "value": {"state": "unavailable", "reason": "receipt_unavailable"}}


def last_pull(realm):
    return _load_pull_receipt(realm)["value"]


def last_pull_at(realm):
    """When this install last took a pull of ``realm``: the taken receipt's ``at``; None before any
    pull, after an unfinished one, or when the receipt cannot be read."""

    value = last_pull(realm)
    return value.get("at") if value.get("state") == "taken" else None


def _store_pull_receipt(realm, sequence, value):
    path = state_path(realm.id, "pull")
    payload = {"sequence": sequence, "value": value}
    data = json.dumps({"payload": payload, "stamp": seal("receipt", _identity(realm), payload)},
                      separators=(",", ":")).encode()
    if len(data) > _LIMIT:
        raise ValueError("Receipt exceeds storage limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)


def _public(value):
    if isinstance(value, list):
        return [_public(v) for v in value]
    if isinstance(value, dict):
        return {k: _public(v) for k, v in value.items()
                if k not in {"message", "detail", "path", "root", "traceback", "error", "content", "data"}}
    return value


@contextmanager
def taking(realm):
    """A crash leaves pending. A refused preflight preserves the last completed operation."""
    previous = _load_pull_receipt(realm)
    sequence = previous["sequence"]
    operation = uuid.uuid4().hex
    details = {"operation_id": operation, "completed": []}
    pending = {"operation_id": operation, "state": "pending", "reason": "applying"}
    try:
        _store_pull_receipt(realm, sequence, pending)
    except (OSError, ValueError) as exc:
        raise RealmSyncError("pull_incomplete", "Cannot record pull intent.", safe_details=details) from exc
    try:
        yield operation
    except Exception as exc:
        if isinstance(exc, RealmSyncError) and exc.code in {"sync_conflict", "stale_revision", "sync_auth_failed"}:
            _store_pull_receipt(realm, sequence, previous["value"])
            raise
        if last_pull(realm) == pending:
            _store_pull_receipt(realm, sequence, dict(pending, state="incomplete", reason="pull_incomplete"))
        if isinstance(exc, RealmSyncError):
            raise
        raise RealmSyncError("pull_incomplete", "Verify the local copy before retrying.", safe_details=details) from exc


def finish(run, operation, head, result, families):
    realm = run.realm
    installation, _, revision = _identity(realm)
    sequence = _load_pull_receipt(realm)["sequence"] + 1
    receipt = dict(state="taken", operation_id=operation, sequence=sequence, install_id=installation,
                   realm_id=realm.id, binding_revision=revision, at=datetime.now(timezone.utc).isoformat(),
                   head=head, outcomes=_public(families), graph_scopes=run.flow_graph.graph_scopes,
                   **{k: result[k] for k in (
                       "changed", "records_held", "records_refused", "artifacts_updated", "dropped_local_changes",
                       "files_with_keys")})
    try:
        _store_pull_receipt(realm, sequence, receipt)
    except (OSError, ValueError, TypeError) as exc:
        raise RealmSyncError("pull_incomplete", "Pull applied but its receipt could not be recorded.",
                             safe_details={"operation_id": operation, "completed": ["applied"]}) from exc
    return receipt
