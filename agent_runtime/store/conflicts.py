"""Sync-conflict sidecars and the revision check, for every store that has them
(program rule 15).

A realm pull that cannot adopt a peer's row writes a conflict SIDECAR beside the
store's files; while it exists, the row is fenced (:func:`guard_no_conflict`), and
resolving it moves the sidecar aside as ``<token>.resolved.json`` stamped with
``resolved_at`` (:func:`archive_conflict_sidecar`). Both are side files (``json_document.write_side_file``): the
caller's hold or resolve tells, never this helper. :func:`check_revision` is the
optimistic-concurrency check a guarded write spends.

:func:`park_conflict_sidecar` is the PULL side: the one best-effort write of
the body a HOLD refused to adopt, for ``persona_instance_sync``, ``board_sync``,
``office_sync`` and ``flow_graph_sync`` (fork-same-jobs ``conflict-sidecars``).

Owners today: ``office_store``. ``board_store``'s three twins
(``_guard_no_conflict``, ``_archive_conflict_sidecar``, ``_check_revision``) fold
here in its own lane. Each store keeps only its own PATHS and its own refusal
token; the rule is here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from hermes_time import now
from agent_runtime.vocabulary import StaleRevision, SyncConflict
from agent_runtime.vocabulary import read_json, to_jsonable

from .json_document import write_side_file

__layer__ = "stores"

__all__ = ["archive_conflict_sidecar", "check_revision", "guard_no_conflict", "park_conflict_sidecar"]


def guard_no_conflict(sidecar_path: Path, refusal: str) -> None:
    """Refuse a write while its row has an unresolved conflict sidecar."""
    if sidecar_path.exists():
        raise SyncConflict(refusal)


def archive_conflict_sidecar(sidecar_path: Path, resolved_path: Path, fallback: dict[str, Any]) -> None:
    """Move a resolved sidecar aside, stamped ``resolved_at``; a no-op when absent.

    An unreadable sidecar still resolves: ``fallback`` (the row's key) is
    written in its place, because the resolution is the operator's decision and
    the file's content is only its evidence.
    """
    if not sidecar_path.exists():
        return
    try:
        payload = read_json(sidecar_path)
    except Exception:
        payload = dict(fallback)
    payload["resolved_at"] = to_jsonable(now())
    write_side_file(resolved_path, payload, indent=2, sort_keys=True)
    sidecar_path.unlink(missing_ok=True)


def park_conflict_sidecar(
    path: Path,
    *,
    ids: Mapping[str, str],
    remote_body: Any,
    local_hash: str | None,
    remote_hash: str | None,
    kind: str | None = None,
    remote_field: str = "remote_body",
) -> bool:
    """Park the body a HOLD refused to adopt: ``{schema_version, **ids, kind, local_hash, remote_hash,
    <remote_field>: remote_body}``.

    Each family keeps its own sidecar keys, which Eternia reads: ``ids`` are the row's identifying fields
    (``realm_id`` + ``graph_id``, ``board_id`` + ``card_id``, ...), ``kind`` is left out when the family records
    none, and ``remote_field`` names the remote body's key (``remote_card``, ``remote_actor``).

    Return whether this write succeeded. A failed write leaves the local
    document untouched and may leave an earlier sidecar in place.
    """
    payload: dict[str, Any] = {"schema_version": 1, **ids}
    if kind is not None:
        payload["kind"] = kind
    payload.update({"local_hash": local_hash, "remote_hash": remote_hash, remote_field: remote_body})
    try:
        write_side_file(path, payload, indent=2, sort_keys=True)
    except Exception:  # a sidecar write failure does not authorize overwriting the local row
        return False
    return True


def check_revision(current: int | None, expected: int | None) -> None:
    """``expected`` (when given) must equal the row's live revision; a missing
    row has no revision, so any expectation against it is stale."""
    if expected is None:
        return
    if current is None or int(current) != int(expected):
        raise StaleRevision(f"stale_revision: expected {expected}, have {current}")
