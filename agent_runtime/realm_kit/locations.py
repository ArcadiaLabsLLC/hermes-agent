"""Where realm sync's tree sits under the store root: the one folder every realm's baselines, conflict copies and
clones live under. Office and lens name their families' baseline and conflict paths beneath it in their own
``locations``; every other family's are in ``realm_locations`` beside this module.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = ["REALM_SYNC_DIRNAME", "realm_sync_root"]


#: The realm-sync tree's top-level directory name, under the store root.
#:
#: Promoted out of the four baseline helpers' bodies (and
#: ``realm_sync.sync_repo_path``'s) for the reason
#: :data:`DELETED_ARCHIVE_DIRNAME` and :data:`OFFICE_ARCHIVE_DIRNAME` were, and
#: under the same rule: the read-model cache's fingerprint now keys a NESTED
#: exclusion on this name (``core_cache._EXCLUDED_NESTED_STORE_NAMES`` — skip an
#: entry literally called ``.git`` anywhere below it), so a second module's
#: correctness depends on agreeing with this one, and a name in that position is
#: IMPORTED there rather than re-typed.
#:
#: **TWO DIFFERENT KEYS LIVE UNDER IT, and confusing them inverts the argument.**
#: ``realm_sync.sync_repo_path`` keys a synced WORKTREE by the realm's SERVER
#: token; the four baseline helpers below key their sidecars by the REALM ID.
#: Both land as children of this one directory. That is why the cache's nested
#: exclusion keys on the literal child name ``.git`` and never on a realm or
#: server token: a token-keyed skip would be wrong in both directions, and
#: ``board_baseline.json`` / ``office_baseline.json`` ARE projection inputs
#: (``snapshot.py`` reads both) that must stay inside the fingerprint.
REALM_SYNC_DIRNAME = "realm_sync"


def realm_sync_root() -> Path:
    """The store root's realm-sync tree — worktrees and baseline sidecars alike."""

    return install_roots.store_root() / REALM_SYNC_DIRNAME
