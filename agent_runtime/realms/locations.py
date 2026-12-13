"""Where realm sync keeps its files under the store root: the realm-sync tree (``realm_sync/<realm>/``) with each
family's baseline and conflict sidecars (never synced, never published), the per-realm sync and publishing clones,
and the level and map stores realm sync carries.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "board_baseline_path",
    "flow_graph_baseline_path",
    "flow_graph_conflict_path",
    "lens_recipe_baseline_path",
    "lens_recipe_conflict_path",
    "lens_recipe_conflicts_root",
    "level_baseline_path",
    "level_conflict_path",
    "level_path",
    "LEVELS_DIRNAME",
    "levels_root",
    "map_baseline_path",
    "map_conflict_path",
    "map_path",
    "MAPS_DIRNAME",
    "maps_root",
    "office_baseline_path",
    "persona_config_baseline_path",
    "persona_instance_baseline_path",
    "persona_instance_dropped_steering_path",
    "prefab_baseline_path",
    "prefab_conflict_path",
    "prefab_conflicts_root",
    "profile_artifact_baseline_path",
    "realm_publishing_clone_dir",
    "REALM_PUBLISHING_CLONES_DIRNAME",
    "realm_sync_clone_dir",
    "REALM_SYNC_CLONES_DIRNAME",
    "REALM_SYNC_DIRNAME",
    "REALM_SYNC_LEGACY_LOCAL_CLONE",
    "realm_sync_root",
    "record_baseline_path",
    "record_conflict_path",
    "record_conflicts_root",
]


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


#: Each realm's own sync clone lives at ``realm_sync/_clones/<realm>`` (RT-REALM-SYNC-ONE-CLONE-PER-REALM).
#: Not ``realm_sync/<realm>``: that is already the realm's baseline folder (the helpers below), and git
#: refuses to clone into a folder that holds files. The leading ``_`` is the namespace guarantee:
#: ``safe_path_token`` strips it, so no realm or server token can ever be named this.
REALM_SYNC_CLONES_DIRNAME = "_clones"


#: The ONE clone every server-less realm shared before clones were per realm (``realm_sync/local``); a
#: server's realms shared ``realm_sync/<server>``. Read only to carry an old install's work over.
REALM_SYNC_LEGACY_LOCAL_CLONE = "local"


def realm_sync_clone_dir(realm_id: str) -> Path:
    """The realm's own sync clone (one per realm, server realms and local realms alike)."""

    return realm_sync_root() / REALM_SYNC_CLONES_DIRNAME / install_roots.safe_path_token(realm_id)


#: Each realm's PUBLISHING clone (``agent_runtime.realms.publishing.realm_publishing``, RT-REALM-PUBLISHING-PUSHES-A-FOLDER): the
#: repository a realm publishes a site from, a second one beside its sync clone, so it never shares that clone's
#: history or working tree. ``_``-led like ``_clones`` for the same reason: no realm token can be named this.
REALM_PUBLISHING_CLONES_DIRNAME = "_publishing"


def realm_publishing_clone_dir(realm_id: str) -> Path:
    """The realm's own publishing clone (one per realm, never the realm id at the realm-sync root)."""

    return realm_sync_root() / REALM_PUBLISHING_CLONES_DIRNAME / install_roots.safe_path_token(realm_id)


def board_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "board_baseline.json"


def office_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "office_baseline.json"


def persona_config_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "persona_config_baseline.json"


def persona_instance_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the replicated persona-INSTANCE family;
    # NEVER synced, NEVER published. Keyed off the REMOTE hash at mint time so a
    # fresh replica reads ZERO drift immediately — without that, the very next
    # `realm sync status` reports the replica as an unpublished local addition
    # and the revert lane offers to archive correct state.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "persona_instance_baseline.json"


def persona_instance_dropped_steering_path(realm_id: str) -> Path:
    # The heal ledger for steering edges phase two DROPPED because the parent
    # they named was absent; NEVER synced, NEVER published, beside the baseline
    # it is always read with. It exists because a dropped edge leaves the local
    # body differing from the remote body while the baseline holds the REMOTE
    # hash — so every later pull reads the row as local drift (``kept_local``)
    # and phase two never re-runs for it. The parent the edge named, plus the
    # remote hash it was dropped against, are the facts that tell that apart
    # from an operator's own re-steer, and nothing else on disk records them.
    return (
        realm_sync_root() / install_roots.safe_path_token(realm_id) / "persona_instance_dropped_steering.json"
    )


#: The workspace LEVEL family's store directory name.
#:
#: A level is the ENVIRONMENT a workspace stands in — the launcher's own ruling
#: R7 ("a level is the ENVIRONMENT; agents and desks are CONTENTS placed on it,
#: stored separately; the two documents never merge"), which is why this is a
#: sibling of :func:`office_root` and never a file inside it.
LEVELS_DIRNAME = "levels"


def levels_root() -> Path:
    return install_roots.store_root() / LEVELS_DIRNAME


def level_path(workspace_id: str) -> Path:
    """One workspace's level document, keyed by the workspace's path token.

    Keyed by the TOKEN and not by an id read out of the file, because hermes
    does not parse this document: the bytes are the launcher's ``SceneSerializer``
    output verbatim and hermes reads exactly two facts from them (it is JSON, it
    carries a ``version``). The office can key on an id inside ``office.json``
    because the office schema is hermes's; this one is not, so the ADDRESS has to
    live in the filename. The token is a pure function of the workspace id, so
    the publish's realm filter tokenizes the ids it holds rather than trying to
    recover an id from a name.
    """

    return levels_root() / f"{install_roots.safe_path_token(workspace_id)}.json"


def level_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the workspace LEVEL family; NEVER synced,
    # NEVER published. Under the realm-sync root rather than beside the levels it
    # describes, for the same construction reason the canvas baseline below is:
    # the publish walk that ships ``store/levels/`` must not be able to pick it up.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "level_baseline.json"


def level_conflict_path(realm_id: str, workspace_token: str) -> Path:
    # Where a HELD level's remote bytes are parked. Two publishers, two
    # environments, one workspace has no natural three-way resolution at
    # whole-document granularity, so the pull holds — and a hold that leaves no
    # copy of what it refused to adopt makes the operator's only exit "pull again
    # and hope". Keyed by the same token the store file is.
    return (
        realm_sync_root()
        / install_roots.safe_path_token(realm_id)
        / "level_conflicts"
        / f"{install_roots.safe_path_token(workspace_token)}.json"
    )


#: The MAP CATALOGUE family's store directory name.
#:
#: Sibling of :data:`LEVELS_DIRNAME`, and the distinction is the whole point of
#: the family: ``store/levels/<workspace>.json`` answers "what environment is
#: THIS workspace standing in", while ``store/maps/<map>.json`` answers "what
#: named scenes does this realm know about at all". A workspace's level is a
#: COPY of a catalogue map's document and stays one — the launcher resolves the
#: caption's display name from the sidecar's ``SavedMapId`` against the
#: catalogue, which is precisely the resolution that answered ``unnamed`` on a
#: second machine while the catalogue was machine-local SharedPreferences.
MAPS_DIRNAME = "maps"


def maps_root() -> Path:
    return install_roots.store_root() / MAPS_DIRNAME


def map_path(map_id: str) -> Path:
    """One catalogue map's document, keyed by the map id's path token.

    Keyed by the TOKEN for :func:`level_path`'s reason and one more of its own:
    the map id is minted by the launcher (``SavedMapId``) and is the key the
    sidecar stores, so hermes must not re-key the document on anything it reads
    out of the bytes. The id is the address; the ``name`` inside is a label that
    an operator is free to change without moving the file.
    """

    return maps_root() / f"{install_roots.safe_path_token(map_id)}.json"


def map_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the MAP CATALOGUE family; NEVER synced,
    # NEVER published — under the realm-sync root rather than beside the maps it
    # describes, so the publish walk that ships ``store/maps/`` cannot pick it up.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "map_baseline.json"


def map_conflict_path(realm_id: str, map_token: str) -> Path:
    # Where a HELD map's remote bytes are parked, for the reason
    # ``level_conflict_path`` states: two authors, one map id, no natural
    # three-way resolution at whole-document granularity — and a hold that left
    # no copy of what it refused would make "pull again and hope" the operator's
    # only exit.
    return (
        realm_sync_root()
        / install_roots.safe_path_token(realm_id)
        / "map_conflicts"
        / f"{install_roots.safe_path_token(map_token)}.json"
    )


def prefab_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the USER PREFAB family; NEVER synced, NEVER
    # published — under the realm-sync root so the walk that ships
    # ``store/prefabs/`` cannot pick it up (``map_baseline_path``'s reason).
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "prefab_baseline.json"


def prefab_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "prefab_conflicts"


def prefab_conflict_path(realm_id: str, profile: str, prefab_id: str) -> Path:
    # Where a HELD prefab's remote bytes are parked (``map_conflict_path``'s
    # reason), nested by profile like the shelf it belongs to.
    return prefab_conflicts_root(realm_id) / install_roots.safe_path_token(profile) / f"{install_roots.safe_path_token(prefab_id)}.json"


def lens_recipe_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the LENS RECIPE family; NEVER synced, NEVER published
    # (``map_baseline_path``'s reason).
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "lens_recipe_baseline.json"


def lens_recipe_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "recipe_conflicts"


def lens_recipe_conflict_path(realm_id: str, workspace_id: str, recipe_id: str) -> Path:
    # Where a HELD recipe's remote bytes are parked, nested by workspace like the shelf.
    return (lens_recipe_conflicts_root(realm_id) / install_roots.safe_path_token(workspace_id)
            / f"{install_roots.safe_path_token(recipe_id)}.json")


def record_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the WORKSPACE and REALM records (``realm_sync.record_merge``);
    # NEVER synced, NEVER published: the copy of each record this machine last published or adopted.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "record_baseline.json"


def record_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "record_conflicts"


def record_conflict_path(realm_id: str, kind: str, record_id: str) -> Path:
    # Where a HELD workspace or realm record's two values of each field it holds are parked.
    return record_conflicts_root(realm_id) / f"{install_roots.safe_path_token(kind)}_{install_roots.safe_path_token(record_id)}.json"


def flow_graph_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the replicated CANVAS family; NEVER synced,
    # NEVER published. Under the realm-sync root rather than beside the graphs it
    # describes, so the publish walk that ships ``flow_graphs/`` cannot pick it
    # up — the same construction that keeps the persona-instance baseline two
    # entries up out of its own family's publish.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "flow_graph_baseline.json"


def flow_graph_conflict_path(realm_id: str, graph_id: str) -> Path:
    # Where a HELD canvas's remote body is parked. Two operators, two drawings,
    # one graph id has no natural three-way resolution, so the pull holds — and a
    # hold that leaves no copy of what it refused to adopt makes the operator's
    # only exit "pull again and hope".
    return (
        realm_sync_root()
        / install_roots.safe_path_token(realm_id)
        / "flow_graph_conflicts"
        / f"{install_roots.safe_path_token(graph_id)}.json"
    )


def profile_artifact_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the per-profile FILE family (MEMORY.md,
    # core-context files, persona prompts); NEVER synced, NEVER published.
    return realm_sync_root() / install_roots.safe_path_token(realm_id) / "profile_artifact_baseline.json"
