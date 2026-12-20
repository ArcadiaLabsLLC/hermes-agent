"""The sync state a realm leaves on this machine, as other features read it: the status sidecar the sync verbs write.

Split out of realm sync (``sidecar`` writes the sidecar) so the snapshot and the workspace
rows read it without importing a sync verb. Pure file reads.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots

__layer__ = "stores"
__all__ = ["read_realm_sync_sidecar", "realm_sync_sidecar_path"]


def realm_sync_sidecar_path(realm_id: str) -> Path:
    return roots.store_root() / "realm_sync_state" / f"{roots.safe_path_token(realm_id)}.json"


def read_realm_sync_sidecar(realm_id: str) -> dict[str, Any] | None:
    """Read the cached sync state written by the sync verbs.

    Pure file read — this is the ONLY realm-sync surface ``build_snapshot`` may
    touch (Decision 7: zero git calls / artifact resolution in the snapshot).
    Returns ``None`` when no sidecar exists (launcher renders "not checked").
    """
    from agent_runtime.realm_kit.revocation import read_realm_revocation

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
