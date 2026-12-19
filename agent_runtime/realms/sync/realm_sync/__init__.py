"""Realm sync — the package map (program rule 16).

Entry points (what calls in):

* ``status.realm_sync_status``, ``publish.publish_realm_sync``,
  ``pull.pull_realm_sync`` — the three verbs ``harness_parts/realm_commands``
  wires; ``realm_revert`` reads the drift rows and the repo helpers.
* ``sidecar.read_realm_sync_sidecar`` and ``sidecar.build_realm_publish_states`` (every realm's
  publish/drift row) — the only surfaces ``build_snapshot``, prompt observability and the skills
  inventory's caller may read (zero git, zero artifact resolution).
* ``revocation.read_realm_shared_from`` — where a left realm's local copy came from, the
  ``shared_from`` the workspace and realm rows carry.
* ``git_authorization.may_publish`` — the publish right, asked by every feature that writes a
  realm-synced artifact (slot declarations, workspace categories and skills, a move out of a shared
  realm); ``git_plumbing.sync_git`` / ``sync_git_backend`` and the ``git_port`` / ``git_binary``
  verbs — the git other features (workspace slots, project files) run through realm sync's port.
* ``models`` / ``families`` — what ``realm_membership``, ``sync_admission`` and
  ``profile_artifact_sync`` import back; neither imports an applier, so the
  lazy cycles with the per-family appliers stay lazy.

Modules, lowest layer first (no module imports one above it — W0-G6), grouped by layer:

Models and policy:

- ``models``: realm sync's error type, the artifact record, the membership boundary, secret and state path sets and
  the LF pin.
- ``families``: the one synced-family vocabulary and the table mapping each path to its family, kind, destination
  and applier.
- ``ledgers``: how two members' resurrection-guard ledgers (workspace lifts, deleted workspaces) merge on pull.
- ``merge_theirs``: a pure-Python three-way text merge where the remote side wins overlapping hunks, for the phone's
  git.

Git:

- ``git_port``: the named git steps realm sync asks for and their typed answers: the one contract both git backends
  meet.
- ``git_plumbing``: picks which git backend answers each call, runs the git program, and holds the shared push, pull,
  merge and reset steps.
- ``git_binary``: the git program's answers to the git port: runs each step's argv and parses git's text.
- ``git_dulwich``: the pure-Python git's answers to the git port for a device with no git program, starting no
  process.
- ``git_dulwich_words``: the phone git's shared words: the ref prefixes, utf-8 bytes both ways, git's refusal for a
  failed step, the sync identity, a config read.
- ``git_dulwich_worktree``: the phone git's working-tree helpers: a hard reset, git's spelling of a status listing,
  and the path filter every step shares.
- ``git_dulwich_local``: the phone git's local steps: the repository, its remotes, branches and refs, the working
  tree, the index and the commit.
- ``git_dulwich_merge``: the phone git's merges and checkouts: a three-way merge favouring one side, and moving the
  working tree to a commit.
- ``git_dulwich_remote``: the phone git's network steps: the transport, brokered smart HTTP, fetch, clone, pull,
  merge from the remote and push.
- ``git_dulwich_history``: the phone git's history: git's default ``log`` walk over a subtree, lazily, and the newest
  version of one.
- ``git_redaction``: makes a git step's error text safe: scrubs config values, secrets and home paths.
- ``git_authorization``: decides who may sync or publish a realm, asked by every feature that writes realm-synced
  data.
- ``host_refusal``: reports a git call the host refused for authorization to the backend, once per verb.
- ``path_diff``: one changed path's diff (``HEAD`` blob against the working file), shared by both git backends.
- ``sync_repo``: the realm's sync clone on this machine: where it is, how it is cloned and kept, and its skills
  folder.
- ``preview``: runs git previews in a private copy of the clone, never touching the live checkout.

Stores and reviews:

- ``guards``: install-local HMAC review stamps over realm state, so an operation refuses when what was reviewed
  changed.
- ``journal``: saves the before images of a locked multi-file change and rolls them back if the change fails.
- ``adoption``: answers whether this machine's store has adopted what its sync clone holds, so stale store copies
  never publish.
- ``publish_scans``: the one-pass scans of boards, office, levels and maps a publish reads.
- ``publish_keep``: decides which board and office documents a publish writes from the store and which keep the
  team's bytes.
- ``persona_artifacts``: resolves the persona profile files and synthesized persona projections a realm publishes,
  with seed and portability guards.
- ``artifacts``: the one pass answering what this realm publishes, across every family.
- ``document_family``: the whole-document synced family (levels, maps): one class merging one stored document per
  entity three ways.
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
- ``revocation``: the revoked mark and the ``shared_from`` record a left realm's local copy keeps.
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

from agent_runtime.realms.sync.realm_sync.models import (
    BASE_PROFILE_NAME,
    HARD_EXCLUDED_PATH_PARTS,
    MembershipDecision,
    RealmMembershipProvider,
    RealmSyncArtifact,
    RealmSyncError,
    SECRET_PATH_MARKERS,
    _safe_display_path,
)
from agent_runtime.realms.sync.realm_sync.families import (
    GENERIC_PULL,
    SYNC_PATH_FAMILIES,
    SyncFamily,
    SyncPathFamily,
    _destination_for_sync_path,
    _is_hard_excluded_path,
    is_secretish_path,
    _kind_for_sync_path,
)
from agent_runtime.realms.sync.realm_sync.ledgers import (
    merge_deleted_workspace_ledgers,
    merge_workspace_lift_ledgers,
)
from agent_runtime.realms.sync.realm_sync.git_port import (
    FetchOutcome,
    PushOutcome,
    SyncGit,
)
from agent_runtime.realms.sync.realm_sync.git_authorization import may_publish
from agent_runtime.realms.sync.realm_sync.git_plumbing import (
    SyncGitBackend,
    _git_clone,
    _sync_git_stdout,
    sync_git,
    sync_git_backend,
)
from agent_runtime.realms.sync.realm_sync.git_redaction import _redact_text
from agent_runtime.realms.sync.realm_sync.sync_repo import (
    _realm_subtree,
    is_skill_folder_junk,
    realm_has_clone,
    realm_skills_dir,
    sync_repo_path,
)
from agent_runtime.realms.sync.realm_sync.git_binary import BinarySyncGit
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
from agent_runtime.realms.sync.realm_sync.revocation import read_realm_shared_from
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
    "sync_git_backend",
    "sync_git",
    "may_publish",
    "SyncGitBackend",
    "SyncGit",
    "PushOutcome",
    "FetchOutcome",
    "BinarySyncGit",
    "BASELINE_FAMILIES",
    "BASE_PROFILE_NAME",
    "DRIFT_KEY_BOARD_DEF",
    "DRIFT_KEY_OFFICE_SURFACE",
    "DRIFT_KIND_ADDED",
    "DRIFT_KIND_CHANGED",
    "DRIFT_KIND_REMOVED",
    "DRIFT_WALKS",
    "GENERIC_PULL",
    "HARD_EXCLUDED_PATH_PARTS",
    "PULL_APPLIERS",
    "SECRET_PATH_MARKERS",
    "SYNC_PATH_FAMILIES",
    "PERSONA_INSTANCE_DRIFT_COUNTS",
    "BoardPublishScan",
    "LevelPublishScan",
    "MapPublishScan",
    "MembershipDecision",
    "OfficePublishScan",
    "PullApplier",
    "RealmMembershipProvider",
    "RealmSyncArtifact",
    "RealmSyncError",
    "StoreDriftItem",
    "SyncFamily",
    "SyncPathFamily",
    "any_store_drift",
    "_append_realm_sync_event",
    "_apply_workspace_tombstones",
    "_assert_no_raw_profile_config",
    "_assert_no_secret_artifacts",
    "_assert_portable_artifacts",
    "board_store_drift",
    "_destination_for_sync_path",
    "drift_counts",
    "_flow_graph_row",
    "_flow_graph_status_row",
    "_git_clone",
    "_is_hard_excluded_path",
    "_kind_for_sync_path",
    "_office_publish_scan",
    "office_store_drift",
    "_office_wanted_persona_ids",
    "_persona_artifacts",
    "_persona_instance_row",
    "_persona_instance_store_drift_items",
    "_realm_subtree",
    "_redact_text",
    "_resolve_artifacts_with_projection",
    "skill_store_drift_items",
    "_safe_display_path",
    "_sync_git_stdout",
    "_workspaces_for_realm",
    "build_realm_publish_states",
    "is_secretish_path",
    "is_skill_folder_junk",
    "merge_deleted_workspace_ledgers",
    "merge_workspace_lift_ledgers",
    "publish_realm_sync",
    "pull_realm_sync",
    "read_realm_shared_from",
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
