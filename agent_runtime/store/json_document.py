"""The versioned JSON document reader: a store file read as ``{schema_version, <collection>: {}}``.

D1.08. Two machine-local stores (``workspace_slot_env``, ``workspace_slot_runs``)
read their file the same way and must answer the same on a fault: a missing,
unreadable or corrupt file, a payload that is not an object, or a collection that
is not an object all read as the EMPTY document of the current schema — never a
raise, never the malformed payload handed on to a writer that would persist it.

:func:`write_side_file` is the one writer of a SIDE FILE (row
``RT-PKG-A-STORE-WRITE-WITH-NO-EVENT-IS-DECIDED-ONCE-FOR-SIDECARS-AND-BASELINES``): a file beside a store's records
that no read model folds as the store's state — a realm family's sync baseline, a conflict sidecar, a derived parse
cache. It owes no store event, by rule: the helper that writes one acts for an operation its caller owns and cannot
name that operation's event, so the caller tells (the sync's summary and event, the owner's watcher notice, the
resolve's ``*.conflict_resolved`` event), or nobody reads the file as state at all (a cache). A store RECORD is
written through ``_write_model`` / ``atomic_json_write`` and appends its event in the same body
(``tests/agent_runtime/test_store_event_invariant.py``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__layer__ = "models"

__all__ = ["read_sync_baseline", "read_versioned_document", "write_side_file", "write_sync_baseline"]


def read_versioned_document(path: Path, *, schema_version: int, collection: str) -> dict[str, Any]:
    """The document at ``path``, or ``{"schema_version": schema_version, collection: {}}`` on any fault."""

    empty: dict[str, Any] = {"schema_version": schema_version, collection: {}}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(payload, dict) or not isinstance(payload.get(collection), dict):
        return empty
    return payload


def read_sync_baseline(path: Path) -> dict[str, str]:
    """A realm family's sync baseline (``{schema_version: 1, entries: {key: hash}}``): its entries, or none on any
    fault. Every realm family keeps its baseline in this one shape (fork-same-jobs ``realm-baselines``)."""

    entries = read_versioned_document(path, schema_version=1, collection="entries")["entries"]
    return {str(key): str(value) for key, value in entries.items()}


def write_sync_baseline(path: Path, entries: dict[str, str]) -> None:
    """Write a realm family's sync baseline atomically, in the shape :func:`read_sync_baseline` reads."""

    write_side_file(path, {"schema_version": 1, "entries": entries}, indent=2, sort_keys=True)


def write_side_file(path: Path, payload: Any, **json_options: Any) -> None:
    """Write a side file atomically (a sync baseline, a conflict sidecar, a derived cache); no store event, by the
    rule in this module's docstring. ``json_options`` go to the JSON dump (``indent``, ``sort_keys``, ``separators``)."""

    from utils import atomic_json_write

    atomic_json_write(path, payload, **json_options)
