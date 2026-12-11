"""The files the sync verbs leave behind: the status sidecar, the manifest, timestamps, events.

``read_realm_sync_sidecar`` is the only realm-sync surface ``build_snapshot`` may
touch; everything here is a best-effort receipt that never fails a sync verb.
"""

from __future__ import annotations

import json
import logging
from datetime import timezone, UTC
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.install_roots import paths
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, Realm
from .families import REALM_MANIFEST_FILENAME
from .models import RealmSyncArtifact, _canonicalize_text_bytes, _safe_display_path
from .ledgers import _skill_tombstone_rows
from .git import _realm_subtree, _sync_state
from .artifacts import (
    _distinct_skill_package_count,
    realm_agent_selection_state,
    realm_workspace_ids,
    tombstoned_workspace_ids,
)
from .workspace_changes import workspace_file_published

logger = logging.getLogger(__name__)

__layer__ = "stores"
__all__ = [
    "_append_realm_sync_event",
    "_held_profile_artifacts",
    "_skipped_workspaces",
    "_sync_result",
    "_timestamp_file",
    "_workspace_sync_statuses",
    "_write_sync_metadata",
    "_write_sync_sidecar",
    "_write_timestamp",
    "read_realm_sync_sidecar",
    "realm_sync_sidecar_path",
]


def _append_realm_sync_event(event_type: str, realm: Realm, *, changed: bool, artifacts: int) -> None:
    """Advance the EventLog watermark after a sync mutation so stream /
    read-model consumers refresh (event-less store/sidecar writes are
    invisible to them). Emitted for pull/publish only — NEVER for
    status, which itself runs off published events and would loop.
    Best effort: a broken event log must not fail the sync verb."""
    try:
        EventLog().append(
            Event(
                now(),
                event_type,
                None,
                None,
                None,
                {
                    "realm_id": realm.id,
                    "changed": changed,
                    "artifacts": artifacts,
                },
            )
        )
    except Exception:  # evidence channel, not the mutation
        pass


def realm_sync_sidecar_path(realm_id: str) -> Path:
    return paths.store_root() / "realm_sync_state" / f"{paths.safe_path_token(realm_id)}.json"


def read_realm_sync_sidecar(realm_id: str) -> dict[str, Any] | None:
    """Read the cached sync state written by the sync verbs.

    Pure file read — this is the ONLY realm-sync surface ``build_snapshot`` may
    touch (Decision 7: zero git calls / artifact resolution in the snapshot).
    Returns ``None`` when no sidecar exists (launcher renders "not checked").
    """
    from .revocation import read_realm_revocation

    revoked = read_realm_revocation(realm_id)
    try:
        raw = json.loads(realm_sync_sidecar_path(realm_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = None
    if not isinstance(raw, dict):
        if revoked is None:
            return None
        raw = {}  # never checked, but revoked: the mark still reaches the snapshot
    return {
        # ``realm_revoked`` mark (``revocation.py``): {reason, revoked_at,
        # host_state} or None. Install-local; the launcher stops the realm's poll.
        "revoked": revoked,
        "state": raw.get("state"),
        "ahead": raw.get("ahead"),
        "behind": raw.get("behind"),
        "skills_drift": raw.get("skills_drift") or [],
        "skill_publish_mode": raw.get("skill_publish_mode") or "all",
        "skill_selection": raw.get("skill_selection") or [],
        # Additive + absent-tolerant, like ``profile_artifacts_held`` below: a
        # sidecar written before the skill-delete ledger existed reports none.
        "skill_tombstones": raw.get("skill_tombstones") or [],
        "skills_published": raw.get("skills_published") or 0,
        "agent_publish_mode": raw.get("agent_publish_mode") or "workspace",
        "agent_selection": raw.get("agent_selection") or [],
        "agents_published": raw.get("agents_published") or 0,
        "conflicts": raw.get("conflicts") or [],
        "last_pull": raw.get("last_pull"),
        "last_publish": raw.get("last_publish"),
        "artifacts": raw.get("artifacts"),
        "checked_at": raw.get("checked_at"),
        "workspace_statuses": raw.get("workspace_statuses") or [],
        # Additive + absent-tolerant: a sidecar written before publish named its skips reports none.
        "skipped_workspaces": raw.get("skipped_workspaces") or [],
        # Additive + absent-tolerant: a sidecar written before the profile-file
        # lane existed simply reports no holds.
        "profile_artifacts_held": raw.get("profile_artifacts_held") or [],
    }


def build_realm_publish_states() -> list[dict[str, Any]]:
    """Per-realm skill publish / drift state from the sync sidecar (pure read).

    ``sync_state`` is ``None`` when the realm has never been checked (the
    Launcher renders that as "not checked", never as in-sync).
    """
    from agent_runtime.store import RealmStore

    rows: list[dict[str, Any]] = []
    for realm in RealmStore().list_all():
        sidecar = read_realm_sync_sidecar(realm.id) or {}
        rows.append(
            {
                "realm_id": realm.id,
                "name": getattr(realm, "name", realm.id) or realm.id,
                "server_bound": bool(getattr(realm, "server_id", None)),
                "sync_state": sidecar.get("state"),
                "skills_drift": list(sidecar.get("skills_drift") or []),
                # Read STRAIGHT from the store realm (fresher than the sidecar,
                # and already loaded) — the picker mode + current selection.
                "skill_publish_mode": getattr(realm, "skill_publish_mode", "all") or "all",
                "skill_selection": sorted(getattr(realm, "skill_selection", None) or []),
                "agent_publish_mode": getattr(realm, "agent_publish_mode", "workspace") or "workspace",
                "agent_selection": sorted(getattr(realm, "agent_selection", None) or []),
                "last_publish": sidecar.get("last_publish"),
                "last_pull": sidecar.get("last_pull"),
                "checked_at": sidecar.get("checked_at"),
            }
        )
    rows.sort(key=lambda row: row["realm_id"])
    return rows


def _held_profile_artifacts(realm: Realm, repo: Path) -> list[str]:
    """Profile-file entity keys currently HELD for this realm.

    A classify-only (``dry_run``) pass through the ONE applier — never a second
    decision table, and never a write from the status path.
    """

    from ..profile_artifact_sync import apply_profile_artifact_pull

    try:
        summary = apply_profile_artifact_pull(realm.id, _realm_subtree(repo, realm.id), dry_run=True)
    except Exception:  # status must never fail over an evidence field
        logger.exception("held profile-artifact classification failed for realm %s", realm.id)
        return []
    return sorted(set(summary.held))


def _write_sync_sidecar(
    realm: Realm,
    *,
    repo: Path,
    git: dict[str, Any],
    skills_drift: list[str],
    artifacts: list[RealmSyncArtifact],
    profile_artifacts_held: list[str] | None = None,
) -> str:
    """Write the realm's sync sidecar; answers the ``checked_at`` it stamped.

    The status answer carries that same stamp (RT-REALM-SYNC-STATUS-CARRIES-CHECKED-AT):
    one clock, so Eternia's "Last checked" never disagrees with the sidecar.
    """
    agent_state = realm_agent_selection_state(realm.id)
    checked_at = now().astimezone(UTC).isoformat()
    payload = {
        "schema_version": 2,
        "realm_id": realm.id,
        "state": _sync_state(git),
        "ahead": git["ahead"],
        "behind": git["behind"],
        "skills_drift": skills_drift,
        "skill_publish_mode": realm.skill_publish_mode,
        "skill_selection": sorted(realm.skill_selection or []),
        "skill_tombstones": _skill_tombstone_rows(realm),
        "skills_published": _distinct_skill_package_count(artifacts),
        "agent_publish_mode": agent_state["mode"],
        "agent_selection": agent_state["selection"],
        "agents_published": len(agent_state["published"]),
        "conflicts": git["conflicts"],
        "last_pull": _timestamp_file(repo, "last_pull.txt"),
        "last_publish": _timestamp_file(repo, "last_publish.txt"),
        "artifacts": len(artifacts),
        "checked_at": checked_at,
        "workspace_statuses": _workspace_sync_statuses(realm, repo),
        "skipped_workspaces": _skipped_workspaces(realm),
        "profile_artifacts_held": list(profile_artifacts_held or []),
    }
    try:
        atomic_json_write(realm_sync_sidecar_path(realm.id), payload)
    except OSError:
        pass  # the sidecar is a best-effort snapshot cache; never fail the sync verb over it
    return checked_at


def _write_sync_metadata(subtree: Path, *, realm: Realm, artifacts: list[RealmSyncArtifact]) -> None:
    manifest = {
        "schema_version": 1,
        "kind": "realm_sync_manifest",
        "realm_id": realm.id,
        "server_id": realm.server_id,
        "generated_at": now().isoformat(),
        "artifacts": [artifact.row() for artifact in artifacts],
    }
    (subtree / REALM_MANIFEST_FILENAME).write_bytes(
        _canonicalize_text_bytes(json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
    )


def _sync_result(realm: Realm, action: str, state: str, artifacts: list[RealmSyncArtifact], *, repo: Path, git: dict[str, Any], changed: bool) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": realm.id,
        "kind": "realm_sync",
        "action": action,
        "state": state,
        "ahead": git["ahead"],
        "behind": git["behind"],
        "conflicts": git["conflicts"],
        "changed": bool(changed),
        "artifacts": [artifact.row() for artifact in artifacts],
        "artifact_count": len(artifacts),
        "secrets_excluded": [],
        "sync_repo": _safe_display_path(repo),
        "updated_at": now(),
        "workspace_statuses": _workspace_sync_statuses(realm, repo),
        "skipped_workspaces": _skipped_workspaces(realm),
    }


#: A workspace's sync state, and a publish's skip reason, when the realm's ``deleted_workspace_ids`` holds it.
WORKSPACE_TOMBSTONED = "tombstoned"


def _skipped_workspaces(realm: Realm) -> list[dict[str, str]]:
    """The workspaces a publish of this realm leaves out, and why — a skip is never silent
    (RT-REALM-PUBLISH-NAMES-A-TOMBSTONED-WORKSPACE)."""

    return [
        {"workspace_id": workspace_id, "reason": WORKSPACE_TOMBSTONED}
        for workspace_id in tombstoned_workspace_ids(realm)
    ]


def _workspace_sync_statuses(realm: Realm, repo: Path) -> list[dict[str, str]]:
    """Return honest per-workspace publication truth for this realm.

    Local realms are device-owned. A server-bound workspace is published only
    when its current store file byte-matches the file in the checked-out realm
    subtree; a missing or changed remote artifact is unpublished. Transient
    syncing is deliberately a launcher phase, never persisted here. A
    workspace the realm's delete ledger holds is ``tombstoned``: no publish ships it.
    """
    tombstoned = set(realm.deleted_workspace_ids or [])
    rows: list[dict[str, str]] = []
    for workspace_id in realm_workspace_ids(realm):
        if workspace_id in tombstoned:
            # The realm's delete ledger holds it: no publish will ship it, so it is
            # never "unpublished" (RT-REALM-PUBLISH-NAMES-A-TOMBSTONED-WORKSPACE).
            state = WORKSPACE_TOMBSTONED
        elif not realm.server_id:
            state = "local"
        else:
            state = "published" if workspace_file_published(repo, realm.id, workspace_id) else "unpublished"
        rows.append({"workspace_id": workspace_id, "state": state})
    return rows


def _timestamp_file(repo: Path, name: str) -> str | None:
    try:
        return (repo / ".git" / "hermes" / name).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _write_timestamp(repo: Path, name: str) -> None:
    path = repo / ".git" / "hermes" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(now().isoformat(), encoding="utf-8")
