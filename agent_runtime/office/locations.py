"""Where the office store keeps its files under the store root: each workspace's surface, its live, archived and
conflicted actor files, the realm's held archive ledger, the store-root graveyard for orphaned surfaces, and each
profile's user prefab shelf and each realm's shared one.

Layout (``<root>`` is ``install_roots.store_root()``)::

    <root>/office/<ws>/office.json             the surface
    <root>/office/<ws>/realm_archived.json     the archive keys the REALM put here (never published)
    <root>/office/<ws>/actors/<token>.json     one live actor
    <root>/office/<ws>/archive/<token>.json    one archived actor (archive-never-delete; not published)
    <root>/office/<ws>/conflicts/<token>.json  one actor's sync conflict sidecar (not published)
    <root>/office_archive/<ws>/                a whole orphaned surface, archived
    <root>/prefabs/<profile>/<prefab>.json     one user prefab, private
    <root>/shared_prefabs/<realm>/<prefab>.json  one prefab shared to a realm

``<token>`` is :func:`~agent_runtime.office.defaults.actor_file_token`, the one filename authority for an actor key.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots
from agent_runtime.realm_kit import realm_sync_root
from agent_runtime.office.defaults import actor_file_token

__layer__ = "models"

__all__ = [
    "prefab_baseline_path",
    "prefab_conflicts_root",
    "prefab_conflict_path",
    "OFFICE_ARCHIVE_DIRNAME",
    "PREFABS_DIRNAME",
    "office_actor_path",
    "office_actors_dir",
    "office_archive_dir",
    "office_archived_actor_path",
    "office_archived_surface_dir",
    "office_conflict_path",
    "office_conflicts_dir",
    "office_dir",
    "office_realm_held_path",
    "office_root",
    "office_surface_archive_root",
    "office_surface_path",
    "prefab_path",
    "prefab_shelves_root",
    "prefabs_root",
    "SHARED_PREFABS_DIRNAME",
    "shared_prefab_path",
    "shared_prefabs_root",
]

#: The orphaned-surface graveyard's directory under the store root. The read-model cache's fingerprint denylist
#: (``core_cache.vocabulary``) imports it to leave that tree out of the store-root walk. Not to be confused with
#: :func:`office_archive_dir` (``office/<ws>/archive/``, archived actor placements, which ARE a projection input).
OFFICE_ARCHIVE_DIRNAME = "office_archive"


def office_root() -> Path:
    return install_roots.store_root() / "office"


def office_dir(workspace_id: str) -> Path:
    return office_root() / install_roots.safe_path_token(workspace_id)


def office_surface_path(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "office.json"


def office_realm_held_path(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "realm_archived.json"


def office_actors_dir(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "actors"


def office_actor_path(workspace_id: str, actor_key: str) -> Path:
    return office_actors_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


def office_archive_dir(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "archive"


def office_archived_actor_path(workspace_id: str, actor_key: str) -> Path:
    return office_archive_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


def office_conflicts_dir(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "conflicts"


def office_conflict_path(workspace_id: str, actor_key: str) -> Path:
    return office_conflicts_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


def office_surface_archive_root() -> Path:
    """The graveyard for a whole orphaned surface: a SIBLING of :func:`office_root`, because
    ``OfficeStore.list_workspaces()`` lists ``office_root()``'s children that hold ``office.json``, so an archive
    nested under it would still be listed."""

    return install_roots.store_root() / OFFICE_ARCHIVE_DIRNAME


def office_archived_surface_dir(workspace_id: str) -> Path:
    return office_surface_archive_root() / install_roots.safe_path_token(workspace_id)


#: A profile's USER PREFAB shelf -- saved group fragments, beside the map
#: catalogue (owner ruling 2026-09-30, ``EterniaLauncher/docs/spatial/planned/
#: SPATIAL_QUEUE_RULINGS_2026-09-30.md``). One directory per launcher profile key,
#: because the launcher's shelf is per signed-in profile and two accounts on one
#: machine keep separate shelves.
PREFABS_DIRNAME = "prefabs"


#: The prefabs shared to a realm: ``<realm>/<prefab>.json``, copies of prefabs on somebody's own shelf.
SHARED_PREFABS_DIRNAME = "shared_prefabs"


def prefab_shelves_root() -> Path:
    """Every profile's shelf: ``store/prefabs/<profile>/``. It never leaves this computer."""

    return install_roots.store_root() / PREFABS_DIRNAME


def shared_prefabs_root() -> Path:
    """Every realm's shared prefabs, the realm-sync family's store root (its token is ``<realm>/<prefab>``)."""

    return install_roots.store_root() / SHARED_PREFABS_DIRNAME


def shared_prefab_path(realm_id: str, prefab_id: str) -> Path:
    return shared_prefabs_root() / install_roots.safe_path_token(realm_id) / f"{install_roots.safe_path_token(prefab_id)}.json"


def prefabs_root(profile: str) -> Path:
    return prefab_shelves_root() / install_roots.safe_path_token(profile)


def prefab_path(profile: str, prefab_id: str) -> Path:
    """One user prefab's document, keyed by the launcher-minted id's path token."""

    return prefabs_root(profile) / f"{install_roots.safe_path_token(prefab_id)}.json"


def prefab_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the SHARED PREFAB family; NEVER synced, NEVER
    # published — under the realm-sync root (``map_baseline_path``'s reason).
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "shared_prefab_baseline.json"


def prefab_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "prefab_conflicts"


def prefab_conflict_path(realm_id: str, shelf: str, prefab_id: str) -> Path:
    # Where a HELD prefab's remote bytes are parked (``map_conflict_path``'s
    # reason), nested like the shelf it belongs to.
    return prefab_conflicts_root(realm_id) / install_roots.safe_path_token(shelf) / f"{install_roots.safe_path_token(prefab_id)}.json"
