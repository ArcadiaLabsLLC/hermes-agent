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

Modules, lowest layer first (no module imports one above it — W0-G6):

=================  ======  =====================================================
module             layer   owns
=================  ======  =====================================================
models             models  ``RealmSyncError``, ``RealmSyncArtifact``, membership
                           boundary, secret/state path sets, the LF pin
families           policy  ``SyncFamily`` (the ONE family vocabulary) and
                           ``SYNC_PATH_FAMILIES`` (path -> family, kind,
                           generic destination, owning applier); the
                           profile-file destination vocabulary; secret /
                           hard-excluded predicates
ledgers            policy  the RD-11 ledger unions
git_port           models  ``SyncGit`` — the named git steps realm sync asks
                           for, and their typed answers (the ONE verb contract)
git_redaction      stores  a git step's stderr made safe: ``-c`` values scrubbed,
                           secrets and home paths redacted
git_plumbing       stores  ``sync_git`` / ``sync_git_backend`` (which git answers,
                           per call), ``run_sync_git`` / ``_sync_git_stdout`` (over
                           ``agent_runtime.vocabulary.git_cmd.run_git``), the
                           shared push/merge steps, the clone's state, revert's
                           reset and folder restore
sync_repo          stores  the realm's clone (``_sync_repo_path``,
                           ``realm_has_clone``), made and kept by
                           ``_ensure_sync_repo``, the team copy pulled in, and
                           its skills folder (``realm_skills_dir``,
                           ``is_skill_folder_junk``)
git_authorization  stores  ``_authorize`` / ``may_publish``: who may sync a realm
git_binary         stores  ``SyncGit`` over the host's git program: today's
                           argv, and the parse of git's text, behind the verbs
host_refusal       stores  a git call the host refused for its authorization,
                           reported to the backend once per verb (re-broker,
                           or the ``git_host_binding_lost`` host-state mark)
publish_scans      stores  the board / office / level / map one-pass scans
persona_artifacts  stores  profile files, the three synthesized projections,
                           the base-seed and portability guards
artifacts          stores  ``_resolve_artifacts_with_projection`` — the ONE
                           "what does this realm publish" pass (a realm's
                           skills are not artifacts: its skills folder is
                           their home, committed in place)
drift              stores  ``DRIFT_WALKS`` -> ``store_drift_items`` and the
                           counts derived from its rows
sidecar            stores  status sidecar, manifest, timestamps, sync events
revocation         stores  the revoked mark and the ``shared_from`` record a
                           left realm's local copy keeps
secret_scan        stores  the secret scan both verbs run
pull_overwrite     stores  the pull's generic overwrite and the realm-JSON
                           reconciliation (``_pulled_artifact_bytes``)
pull_accounting    stores  the pull envelope's family rows and the workspace
                           tombstones applied last
pull               lanes   ``pull_realm_sync`` over ``PULL_APPLIERS`` (ORDER is
                           the argument)
publish            lanes   ``publish_realm_sync`` and ``BASELINE_FAMILIES``
status             lanes   ``realm_sync_status``
history            lanes   ``realm_sync_history`` — the published versions,
                           ``git log`` over the realm subtree (read-only)
remote             lanes   ``remote set|clear``: a local realm's backup remote,
                           through the credential's adoption path
=================  ======  =====================================================

Stores written: the realm sync git repo (``sync_repo``), ``realm_sync_state/``
(``sidecar``), the per-family baselines (through each applier), the event log
(``sidecar``). The per-family appliers (``board_sync``, ``office_sync``,
``level_sync``, ``map_sync``, ``persona_config_sync``, ``persona_instance_sync``,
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
    _canonicalize_text_bytes,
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
    _sync_repo_path,
    is_skill_folder_junk,
    realm_has_clone,
    realm_skills_dir,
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
from agent_runtime.realms.sync.realm_sync.drift import (
    DRIFT_FAMILY_BOARD,
    DRIFT_FAMILY_BOARD_CARD,
    DRIFT_FAMILY_FLOW_GRAPH,
    DRIFT_FAMILY_OFFICE_ACTOR,
    DRIFT_FAMILY_OFFICE_SURFACE,
    DRIFT_FAMILY_PERSONA_INSTANCE,
    DRIFT_FAMILY_SKILL,
    DRIFT_FAMILY_PERSONA_DEFINITION,
    DRIFT_KEY_BOARD_DEF,
    DRIFT_KEY_OFFICE_SURFACE,
    DRIFT_KIND_ADDED,
    DRIFT_KIND_CHANGED,
    DRIFT_KIND_REMOVED,
    DRIFT_WALKS,
    StoreDriftItem,
    _PERSONA_INSTANCE_DRIFT_COUNTS,
    _any_store_drift,
    _board_store_drift,
    _drift_counts,
    _office_store_drift,
    _persona_instance_store_drift_items,
    skill_store_drift_items,
    store_drift_items,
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
    "DRIFT_FAMILY_BOARD",
    "DRIFT_FAMILY_BOARD_CARD",
    "DRIFT_FAMILY_FLOW_GRAPH",
    "DRIFT_FAMILY_OFFICE_ACTOR",
    "DRIFT_FAMILY_OFFICE_SURFACE",
    "DRIFT_FAMILY_PERSONA_DEFINITION",
    "DRIFT_FAMILY_PERSONA_INSTANCE",
    "DRIFT_FAMILY_SKILL",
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
    "_PERSONA_INSTANCE_DRIFT_COUNTS",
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
    "_any_store_drift",
    "_append_realm_sync_event",
    "_apply_workspace_tombstones",
    "_assert_no_raw_profile_config",
    "_assert_no_secret_artifacts",
    "_assert_portable_artifacts",
    "_board_store_drift",
    "_canonicalize_text_bytes",
    "_destination_for_sync_path",
    "_drift_counts",
    "_flow_graph_row",
    "_flow_graph_status_row",
    "_git_clone",
    "_is_hard_excluded_path",
    "_kind_for_sync_path",
    "_office_publish_scan",
    "_office_store_drift",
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
    "_sync_repo_path",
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
]
