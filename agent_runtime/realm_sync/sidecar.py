"""The files the sync verbs leave behind: the status sidecar, the manifest, timestamps, events.

Everything here is a best-effort receipt that never fails a sync verb. Reading the sidecar back is realm-kit's
(``sync_state.read_realm_sync_sidecar``, the only realm-sync surface ``build_snapshot`` may touch).
"""

from __future__ import annotations

import json
import logging
from datetime import timezone, UTC
from pathlib import Path
from typing import Any

from hermes_time import now
from utils import atomic_json_write

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, Realm
from agent_runtime.realm_kit import REALM_MANIFEST_FILENAME
from agent_runtime.realm_kit import RealmSyncArtifact, _safe_display_path
from agent_runtime.vocabulary import canonicalize_text_bytes
from agent_runtime.install_roots import roots
from agent_runtime.realm_git import _sync_state, sync_git
from agent_runtime.realm_kit import read_realm_sync_sidecar, realm_sync_sidecar_path
from agent_runtime.realm_git import _realm_subtree
from agent_runtime.realm_sync.artifacts import (
    _distinct_skill_package_count,
    realm_agent_selection_state,
    realm_workspace_ids,
    skill_folder_artifacts,
    tombstoned_workspace_ids,
)
from agent_runtime.realm_sync.workspace_changes import (
    WORKSPACE_ADDED, WORKSPACE_CHANGED, realm_published_in_clone, workspace_publish_changes,
)
from agent_runtime.realm_sync.adoption import store_adopted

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
    "backup_facts",
    "remote_holds_realm",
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


def build_realm_publish_states() -> list[dict[str, Any]]:
    """Per-realm publish state from the sync sidecar (pure read).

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
                # Read STRAIGHT from the store realm (fresher than the sidecar,
                # and already loaded) — the agent picker mode + current selection.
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

    from agent_runtime.realm_families import apply_profile_artifact_pull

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
    artifacts: list[RealmSyncArtifact],
    profile_artifacts_held: list[str] | None = None,
    agent_state: dict[str, Any] | None = None,
    workspace_statuses: list[dict] | None = None,
    sync_state: str | None = None,
    last_pull: str | None = None,
) -> str:
    """Write the realm's sync sidecar; answers the ``checked_at`` it stamped.

    The status answer carries that same stamp (RT-REALM-SYNC-STATUS-CARRIES-CHECKED-AT):
    one clock, so Eternia's "Last checked" never disagrees with the sidecar.
    """
    # A publish has already pushed. Never reopen the privacy boundary to describe it.
    if agent_state is None:
        agent_state = realm_agent_selection_state(realm.id)
    checked_at = now().astimezone(UTC).isoformat()
    payload = {
        "schema_version": 2,
        "realm_id": realm.id,
        "state": sync_state or _sync_state(git),
        "ahead": git["ahead"],
        "behind": git["behind"],
        "skills_published": _distinct_skill_package_count(skill_folder_artifacts(_realm_subtree(repo, realm.id))),
        "agent_publish_mode": agent_state["mode"],
        "agent_selection": agent_state["selection"],
        "agents_published": len(agent_state["published"]),
        "conflicts": git["conflicts"],
        "last_pull": last_pull,
        **backup_facts(repo, realm),
        "artifacts": len(artifacts),
        "checked_at": checked_at,
        "workspace_statuses": workspace_statuses if workspace_statuses is not None else _workspace_sync_statuses(realm, repo),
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
        canonicalize_text_bytes(json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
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


def _workspace_sync_statuses(realm: Realm, repo: Path, *, changes=None, adopted=None) -> list[dict[str, str]]:
    """Only a pending add or edit to an adopted team copy earns a workspace badge."""
    rows = []
    tombstoned = set(realm.deleted_workspace_ids or [])
    published = realm_published_in_clone(repo, realm.id)
    if changes is None:
        changes = workspace_publish_changes(realm, repo)
    if adopted is None:
        adopted = store_adopted(repo, realm.id)
    waiting = {row["workspace_id"] for row in changes if row["change"] in (WORKSPACE_ADDED, WORKSPACE_CHANGED)}
    for workspace_id in realm_workspace_ids(realm):
        if workspace_id in tombstoned:
            state = WORKSPACE_TOMBSTONED
        elif not realm.server_id:
            state = "local"
        elif not adopted:
            state = "behind"
        elif not published:
            state = "never_published"
        else:
            state = "unpublished" if workspace_id in waiting else "published"
        rows.append({"workspace_id": workspace_id, "state": state})
    return rows


def remote_holds_realm(repo: Path, realm_id: str) -> bool:
    """Whether the remote's copy, as this machine last saw it, holds the realm: the one proof of a backup. A
    publish with no remote, or into a repository nothing has reached yet, leaves none."""

    git = sync_git(repo)
    upstream, token = git.upstream(), roots.safe_path_token(realm_id)
    return bool(upstream) and f"realms/{token}/store/realms/{token}.json" in git.tree_paths(upstream)


def backup_facts(repo: Path, realm: Realm) -> dict[str, Any]:
    """The record's and the status answer's ``backed_up`` (:func:`remote_holds_realm`) and ``last_publish``: when
    this machine last published the realm, None for a local realm its remote does not hold."""

    backed_up = remote_holds_realm(repo, realm.id)
    told = realm.server_id or backed_up
    return {"last_publish": _timestamp_file(repo, "last_publish.txt") if told else None, "backed_up": backed_up}


def _timestamp_file(repo: Path, name: str) -> str | None:
    try:
        return (repo / ".git" / "hermes" / name).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _write_timestamp(repo: Path, name: str) -> None:
    path = repo / ".git" / "hermes" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(now().isoformat(), encoding="utf-8")
