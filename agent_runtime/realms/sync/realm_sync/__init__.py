"""Realm sync — the package map (program rule 16).

Entry points (what calls in):

* ``status.realm_sync_status``, ``publish.publish_realm_sync``,
  ``pull.pull_realm_sync`` — the three verbs ``harness_parts/realm_commands``
  wires; ``realm_revert`` reads the drift rows and the repo helpers.
* ``sidecar.read_realm_sync_sidecar`` and ``sidecar.build_realm_publish_states`` (every realm's
  publish/drift row) — the only surfaces ``build_snapshot``, prompt observability and the skills
  inventory's caller may read (zero git, zero artifact resolution).
* The git it runs, the synced-family table, the document store, the review stamps, the revoked mark and the
  membership credential are realm-kit's (``agent_runtime.realm_kit``), imported through its door.

Modules, lowest layer first (no module imports one above it — W0-G6), grouped by layer:

Models and policy:

- ``ledgers``: how two members' resurrection-guard ledgers (workspace lifts, deleted workspaces) merge on pull.

Git:

- ``sync_repo``: the realm's sync clone on this machine: where it is, how it is cloned and kept, and its skills
  folder.
- ``preview``: runs git previews in a private copy of the clone, never touching the live checkout.

Stores and reviews:

- ``journal``: saves the before images of a locked multi-file change and rolls them back if the change fails.
- ``adoption``: answers whether this machine's store has adopted what its sync clone holds, so stale store copies
  never publish.
- ``publish_scans``: the one-pass scans of boards, office, levels and maps a publish reads.
- ``publish_keep``: decides which board and office documents a publish writes from the store and which keep the
  team's bytes.
- ``persona_artifacts``: resolves the persona profile files and synthesized persona projections a realm publishes,
  with seed and portability guards.
- ``artifacts``: the one pass answering what this realm publishes, across every family.
- ``record_merge``: merges the workspace and realm records field by field against the last-published baseline on
  pull.
- ``drift``: walks every family for unpublished local changes.
- ``drift_items``: the drift words, the one drifted-item shape and each family's baseline key.
- ``drift_counts``: the per-family unpublished-change count tables and the any-drift check.
- ``level_drift``: the workspace level family's part of the drift walk.
- ``lens_recipe_drift``: the shared Lens recipe family's drift rows and its revert arm.
- ``settle``: after adopting the team's copy, records each adopted key's baseline hash so nothing is left to publish.
- ``workspace_changes``: what this machine's next publish would do to the realm's workspaces, for the status read.
- ``sidecar``: the files sync verbs leave behind: the status sidecar, manifest, timestamps and events, read by the
  snapshot.
- ``secret_scan``: refuses any artifact that is secret-shaped by path or holds a secret assignment, on publish and
  pull.
- ``pull_overwrite``: the pull's generic overwrite of families with no merge and its realm-JSON reconciliation.

Lanes (the verbs):

- ``pull_accounting``: the pull's per-family result rows and the workspace tombstones applied last.
- ``pull_receipt``: the install-private, tamper-stamped record of the last pull taken, kept pending while one runs.
- ``holds``: lists the live conflicts a pull parked and settles one by taking the local or the team's value.
- ``pull``: ``pull_realm_sync``: brings the team's commits in and runs each family's applier in order.
- ``publish``: ``publish_realm_sync``: commits and pushes this machine's realm data and updates the baselines.
- ``status``: ``realm_sync_status``: the realm's sync state: ahead, behind, unpublished changes and conflicts.
- ``history``: the realm's published versions, read-only from ``git log`` over the realm subtree.
- ``remote``: points a server-less realm at a backup repository, or clears it.

Stores written: the realm sync git repo (``sync_repo``), ``realm_sync_state/``
(``sidecar``), the per-family baselines (through each applier), the event log
(``sidecar``). The per-family appliers (``board_sync``, ``office_sync``,
``level_sync``, ``map_sync``, ``persona_config_pull``, ``persona_instance_sync``,
``flow_graph_sync``, ``profile_artifact_sync``) are imported LAZILY, inside the
function that calls them, and must stay that way.

Re-exported below: every public name, plus each private name a module outside
this package imports today, so no importer's path changed with the split.
"""

from __future__ import annotations

from agent_runtime.realms.sync.realm_sync.ledgers import (
    merge_deleted_workspace_ledgers,
    merge_workspace_lift_ledgers,
)
from agent_runtime.realms.sync.realm_sync.sync_repo import (
    _realm_subtree,
    is_skill_folder_junk,
    realm_has_clone,
    realm_skills_dir,
    sync_repo_path,
)
from agent_runtime.realms.sync.realm_sync.publish_scans import (
    BoardPublishScan,
    LevelPublishScan,
    MapPublishScan,
    OfficePublishScan,
    _office_publish_scan,
)
from agent_runtime.realms.sync.realm_sync.persona_artifacts import (
    _assert_no_raw_profile_config,
    _assert_portable_artifacts,
    _flow_graph_row,
    _office_wanted_persona_ids,
    _persona_artifacts,
    _persona_instance_row,
)
from agent_runtime.realms.sync.realm_sync.artifacts import (
    _resolve_artifacts_with_projection,
    _workspaces_for_realm,
    realm_agent_selection_state,
    resolve_realm_sync_artifacts,
    sync_artifacts_for_workspace_agent,
)
from agent_runtime.realms.sync.realm_sync.drift_items import (
    DRIFT_KEY_BOARD_DEF,
    DRIFT_KEY_OFFICE_SURFACE,
    DRIFT_KIND_ADDED,
    DRIFT_KIND_CHANGED,
    DRIFT_KIND_REMOVED,
    StoreDriftItem,
)
from agent_runtime.realms.sync.realm_sync.drift import (
    DRIFT_WALKS,
    _persona_instance_store_drift_items,
    skill_store_drift_items,
    store_drift_items,
)
from agent_runtime.realms.sync.realm_sync.drift_counts import (
    PERSONA_INSTANCE_DRIFT_COUNTS,
    any_store_drift,
    board_store_drift,
    drift_counts,
    office_store_drift,
)
from agent_runtime.realms.sync.realm_sync.sidecar import (
    _append_realm_sync_event,
    build_realm_publish_states,
    read_realm_sync_sidecar,
    realm_sync_sidecar_path,
)
from agent_runtime.realms.sync.realm_sync.secret_scan import _assert_no_secret_artifacts
from agent_runtime.realms.sync.realm_sync.pull_accounting import _apply_workspace_tombstones
from agent_runtime.realms.sync.realm_sync.pull import (
    PULL_APPLIERS,
    PullApplier,
    pull_realm_sync,
)
from agent_runtime.realms.sync.realm_sync.publish import (
    BASELINE_FAMILIES,
    publish_realm_sync,
)
from agent_runtime.realms.sync.realm_sync.status import (
    _flow_graph_status_row,
    realm_sync_status,
)

__layer__ = "lanes"
__all__ = [
    "BASELINE_FAMILIES",
    "DRIFT_KEY_BOARD_DEF",
    "DRIFT_KEY_OFFICE_SURFACE",
    "DRIFT_KIND_ADDED",
    "DRIFT_KIND_CHANGED",
    "DRIFT_KIND_REMOVED",
    "DRIFT_WALKS",
    "PULL_APPLIERS",
    "PERSONA_INSTANCE_DRIFT_COUNTS",
    "BoardPublishScan",
    "LevelPublishScan",
    "MapPublishScan",
    "OfficePublishScan",
    "PullApplier",
    "StoreDriftItem",
    "any_store_drift",
    "_append_realm_sync_event",
    "_apply_workspace_tombstones",
    "_assert_no_raw_profile_config",
    "_assert_no_secret_artifacts",
    "_assert_portable_artifacts",
    "board_store_drift",
    "drift_counts",
    "_flow_graph_row",
    "_flow_graph_status_row",
    "_office_publish_scan",
    "office_store_drift",
    "_office_wanted_persona_ids",
    "_persona_artifacts",
    "_persona_instance_row",
    "_persona_instance_store_drift_items",
    "_realm_subtree",
    "_resolve_artifacts_with_projection",
    "skill_store_drift_items",
    "_workspaces_for_realm",
    "build_realm_publish_states",
    "is_skill_folder_junk",
    "merge_deleted_workspace_ledgers",
    "merge_workspace_lift_ledgers",
    "publish_realm_sync",
    "pull_realm_sync",
    "read_realm_sync_sidecar",
    "realm_agent_selection_state",
    "realm_has_clone",
    "realm_sync_sidecar_path",
    "realm_skills_dir",
    "realm_sync_status",
    "resolve_realm_sync_artifacts",
    "store_drift_items",
    "sync_artifacts_for_workspace_agent",
    "sync_repo_path",
]
