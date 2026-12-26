"""The sync state a realm leaves on this machine, as other features read it: the status sidecar the sync verbs write.

Split out of realm sync (``sidecar`` writes the sidecar) so the snapshot and the workspace
rows read it without importing a sync verb. Pure file reads.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit.realm_locations import realm_sync_clone_dir

__layer__ = "stores"
__all__ = ["read_realm_sync_sidecar", "realm_sync_sidecar_path"]


def realm_sync_sidecar_path(realm_id: str) -> Path:
    return roots.store_root() / "realm_sync_state" / f"{roots.safe_path_token(realm_id)}.json"


def _backed_up_by_files(realm_id: str, record: dict[str, Any]) -> bool | None:
    """``backed_up`` for a record written before it was kept: True or False where the files prove it, else None
    (not checked yet; the next status check writes it). Reads the clone's own ref files, no git call."""

    if not (record.get("last_publish") or record.get("last_pull") or record.get("behind")
            or record.get("state") == "behind"):
        return False  # only ever checked: nothing left this machine or came to it
    git, token = realm_sync_clone_dir(realm_id) / ".git", roots.safe_path_token(realm_id)
    try:
        if '[remote "' not in (git / "config").read_text(encoding="utf-8"):
            return False  # a publish that only committed here
        branch = (git / "HEAD").read_text(encoding="utf-8").strip().removeprefix("ref: refs/heads/")
        packed = git / "packed-refs"
        tips = {}
        for line in packed.read_text(encoding="utf-8").splitlines() if packed.exists() else ():
            sha, _, ref = line.partition(" ")
            tips[ref] = sha
        for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"):
            if (git / ref).is_file():
                tips[ref] = (git / ref).read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    mine, theirs = tips.get(f"refs/heads/{branch}"), tips.get(f"refs/remotes/origin/{branch}")
    held = (git.parent / "realms" / token / "store" / "realms" / f"{token}.json").exists()
    return True if held and mine and mine == theirs else None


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
    backed_up = raw["backed_up"] if isinstance(raw.get("backed_up"), bool) else _backed_up_by_files(realm_id, raw)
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
        "last_publish": raw.get("last_publish") if backed_up is not False else None,
        # Whether the realm's remote holds it: a push that arrived, or a copy found there. None: not checked yet.
        "backed_up": backed_up,
        "artifacts": raw.get("artifacts"),
        "checked_at": raw.get("checked_at"),
        "workspace_statuses": raw.get("workspace_statuses") or [],
        # Additive + absent-tolerant: a sidecar written before publish named its skips reports none.
        "skipped_workspaces": raw.get("skipped_workspaces") or [],
        # Additive + absent-tolerant: a sidecar written before the profile-file
        # lane existed simply reports no holds.
        "profile_artifacts_held": raw.get("profile_artifacts_held") or [],
    }
