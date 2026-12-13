"""Where the runtime's own stores keep their files under the store root: the workspace and realm records and their
active pointers, runs and incidents, the event log and its slices, the lock folder, and the two store-root trees the
snapshot's fingerprint leaves out (the compaction graveyard and the derived caches).

Layout (``<root>`` is ``install_roots.store_root()``)::

    <root>/workspaces/<id>.json   <root>/active_workspace.json
    <root>/realms/<id>.json       <root>/active_realm.json      <root>/default_realm.json
    <root>/runs/<id>.json         <root>/incidents/<id>.json
    <root>/events.jsonl           <root>/events_manifest.json   <root>/events_journal.json   <root>/events_archive/
    <root>/locks/                 <root>/deleted_archive/       <root>/derived_cache/
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "DELETED_ARCHIVE_DIRNAME",
    "DERIVED_CACHE_DIRNAME",
    "active_realm_path",
    "active_workspace_path",
    "default_realm_path",
    "deleted_archive_dir",
    "derived_cache_dir",
    "events_archive_dir",
    "events_journal_path",
    "events_manifest_path",
    "events_path",
    "incident_path",
    "incidents_dir",
    "lock_dir",
    "realm_path",
    "realms_dir",
    "run_path",
    "runs_dir",
    "workspace_path",
    "workspaces_dir",
]

#: The per-task compaction graveyard. The read-model cache's fingerprint denylist (``core_cache.vocabulary``) imports
#: it to leave the tree out of the store-root walk: a name a second module must agree on is imported, never re-typed.
DELETED_ARCHIVE_DIRNAME = "deleted_archive"

#: Derived, machine-local caches a new process reuses (``skill_frontmatter.json``, owner ruling 2026-10-10). Imported
#: by the two denylists that must agree with it: the core cache's store-root fingerprint and realm sync's
#: ``HARD_EXCLUDED_PATH_PARTS`` (a derived cache never travels).
DERIVED_CACHE_DIRNAME = "derived_cache"


def workspaces_dir() -> Path:
    return install_roots.store_root() / "workspaces"


def workspace_path(workspace_id: str) -> Path:
    return workspaces_dir() / f"{install_roots.safe_path_token(workspace_id)}.json"


def active_workspace_path() -> Path:
    return install_roots.store_root() / "active_workspace.json"


def realms_dir() -> Path:
    return install_roots.store_root() / "realms"


def realm_path(realm_id: str) -> Path:
    return realms_dir() / f"{install_roots.safe_path_token(realm_id)}.json"


def active_realm_path() -> Path:
    return install_roots.store_root() / "active_realm.json"


def default_realm_path() -> Path:
    """The account's default-realm pointer (RT-ACCOUNT-DEFAULT-REALM)."""
    return install_roots.store_root() / "default_realm.json"


def runs_dir() -> Path:
    return install_roots.store_root() / "runs"


def run_path(run_id: str) -> Path:
    return runs_dir() / f"{run_id}.json"


def incidents_dir() -> Path:
    return install_roots.store_root() / "incidents"


def incident_path(incident_id: str) -> Path:
    return incidents_dir() / f"{incident_id}.json"


def events_path() -> Path:
    """The base live event-log file: before any rotation the whole log; after the first, the sealed base-offset slice
    while appends move to a fresh live file under :func:`events_archive_dir`. Read the whole log through
    ``store.event_rotation`` (manifest-backed); this path stays the manifest's base-0 slice name."""
    return install_roots.store_root() / "events.jsonl"


def events_manifest_path() -> Path:
    """The rotated log's slice manifest; absent until the first rotation, when :func:`events_path` is the whole log."""
    return install_roots.store_root() / "events_manifest.json"


def events_journal_path() -> Path:
    """This store's journal id (``store/event_cursor.py``): minted once, so a ``runtime.events.after`` cursor from
    another store is never read as an offset into this one."""
    return install_roots.store_root() / "events_journal.json"


def events_archive_dir() -> Path:
    """Rotated event-log slices: archive-never-delete, offset-load-bearing (not :func:`deleted_archive_dir`)."""
    return install_roots.store_root() / "events_archive"


def lock_dir() -> Path:
    return install_roots.store_root() / "locks"


def deleted_archive_dir() -> Path:
    return install_roots.store_root() / DELETED_ARCHIVE_DIRNAME


def derived_cache_dir() -> Path:
    return install_roots.store_root() / DERIVED_CACHE_DIRNAME
