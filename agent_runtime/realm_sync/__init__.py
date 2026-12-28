"""Keeps a realm's clone and your stores in step: the repository, publish, pull, drift, status, history, settling a
held conflict, and the checked scope every realm request runs in.

The door of the fork feature ``realm-sync``, ordered below ``realms`` and above ``realm-families`` (the per-family
appliers it runs): upstream code, the serve's RPC methods and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door.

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

- ``realm_scope``: checks a realm request's install, realm, workspace and reviewed binding stamp before any realm
  operation runs; the realms' membership verbs and this feature's pull and holds read it.
- ``journal``: saves the before images of a locked multi-file change and rolls them back if the change fails.
- ``adoption``: answers whether this machine's store has adopted what its sync clone holds, so stale store copies
  never publish.
- ``publish_scans``: the one-pass scans of office, levels and maps a publish reads.
- ``publish_keep``: decides which office documents a publish writes from the store and which keep the
  team's bytes.
- ``persona_artifacts``: resolves the persona profile files and synthesized persona projections a realm publishes,
  with seed and portability guards.
- ``artifacts``: the one pass answering what this realm publishes, across every family.
- ``record_merge``: merges the workspace and realm records field by field against the last-published baseline on
  pull.
- ``drift``: walks every family for unpublished local changes.
- ``skill_swap``: replaces one skill's folder in the clone, and gives it its old one back after a kill halfway.
- ``first_pull``: brings the team's copy into the clone, also when the two never shared a commit.
- ``own_skills``: a skill both sides changed gives way to the team's, and the person's own goes to the skills archive.
- ``held_documents``: a map, prefab, level or recipe both sides changed waits for the choice; the other copy is kept.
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
- ``unsent``: commits the realm's repository never got: one that holds a key is taken back before the next publish.
- ``pull_overwrite``: the pull's generic overwrite of families with no merge and its realm-JSON reconciliation.

Lanes (the verbs):

- ``pull_accounting``: the pull's per-family result rows and the workspace tombstones applied last.
- ``pull_receipt``: the install-private, tamper-stamped record of the last pull taken, kept pending while one runs.
- ``holds``: lists the live conflicts a pull parked and settles one by taking the local or the team's value.
- ``pull``: ``pull_realm_sync``: brings the team's commits in and runs each family's applier in order.
- ``agent_skills``: the changed shared skills not known to be the person's, which only a publish that names what was shown takes along.
- ``publish``: ``publish_realm_sync``: commits and pushes this machine's realm data and updates the baselines.
- ``names``: the names of what a status read tells by id, for whoever draws it.
- ``status``: ``realm_sync_status``: the realm's sync state: ahead, behind, unpublished changes and conflicts.
- ``changes``: what the next publish would send, one row per file, and one file's diff.
- ``history``: the realm's published versions, read-only from ``git log`` over the realm subtree.
- ``remote``: points a server-less realm at a backup repository, or clears it.

Stores written: the realm sync git repo (``sync_repo``), ``realm_sync_state/``
(``sidecar``), the per-family baselines (through each applier), the event log
(``sidecar``). The per-family appliers (``office_sync``,
``level_sync``, ``map_sync``, ``persona_config_pull``, ``persona_instance_sync``,
``flow_graph_sync``, ``profile_artifact_sync``) are imported LAZILY, inside the
function that calls them, and must stay that way.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "_append_realm_sync_event": "agent_runtime.realm_sync.sidecar",
    "_apply_workspace_tombstones": "agent_runtime.realm_sync.pull_accounting",
    "_assert_no_raw_profile_config": "agent_runtime.realm_sync.persona_artifacts",
    "_assert_no_secret_artifacts": "agent_runtime.realm_sync.secret_scan",
    "_assert_portable_artifacts": "agent_runtime.realm_sync.persona_artifacts",
    "_flow_graph_row": "agent_runtime.realm_sync.persona_artifacts",
    "_flow_graph_status_row": "agent_runtime.realm_sync.status",
    "_office_publish_scan": "agent_runtime.realm_sync.publish_scans",
    "_office_wanted_persona_ids": "agent_runtime.realm_sync.persona_artifacts",
    "_persona_artifacts": "agent_runtime.realm_sync.persona_artifacts",
    "_persona_instance_row": "agent_runtime.realm_sync.persona_artifacts",
    "_persona_instance_store_drift_items": "agent_runtime.realm_sync.drift",
    "_resolve_artifacts_with_projection": "agent_runtime.realm_sync.artifacts",
    "_workspaces_for_realm": "agent_runtime.realm_sync.artifacts",
    "adoption_stamp": "agent_runtime.realm_sync.realm_scope",
    "any_store_drift": "agent_runtime.realm_sync.drift_counts",
    "apply_lens_recipe": "agent_runtime.realm_sync.lens_recipe_drift",
    "BASELINE_FAMILIES": "agent_runtime.realm_sync.publish",
    "build_realm_publish_states": "agent_runtime.realm_sync.sidecar",
    "binding": "agent_runtime.realm_sync.realm_scope",
    "check_install": "agent_runtime.realm_sync.realm_scope",
    "checked_scope": "agent_runtime.realm_sync.realm_scope",
    "changed_file": "agent_runtime.realm_sync.changes",
    "changed_rows": "agent_runtime.realm_sync.changes",
    "clear_realm_backup_remote": "agent_runtime.realm_sync.remote",
    "drift_counts": "agent_runtime.realm_sync.drift_counts",
    "DRIFT_KEY_OFFICE_SURFACE": "agent_runtime.realm_sync.drift_items",
    "DRIFT_KIND_ADDED": "agent_runtime.realm_sync.drift_items",
    "DRIFT_KIND_CHANGED": "agent_runtime.realm_sync.drift_items",
    "DRIFT_KIND_REMOVED": "agent_runtime.realm_sync.drift_items",
    "DRIFT_WALKS": "agent_runtime.realm_sync.drift",
    "invalid": "agent_runtime.realm_sync.realm_scope",
    "last_pull": "agent_runtime.realm_sync.pull_receipt",
    "lens_recipe_content_hash": "agent_runtime.realm_sync.lens_recipe_drift",
    "LevelPublishScan": "agent_runtime.realm_sync.publish_scans",
    "document_holds": "agent_runtime.realm_sync.holds",
    "live_holds": "agent_runtime.realm_sync.holds",
    "names_told": "agent_runtime.realm_sync.names",
    "MapPublishScan": "agent_runtime.realm_sync.publish_scans",
    "merge_deleted_workspace_ledgers": "agent_runtime.realm_sync.ledgers",
    "merge_workspace_lift_ledgers": "agent_runtime.realm_sync.ledgers",
    "offer": "agent_runtime.realm_sync.holds",
    "OfficePublishScan": "agent_runtime.realm_sync.publish_scans",
    "OfficeTakeSettle": "agent_runtime.realm_sync.settle",
    "PERSONA_INSTANCE_DRIFT_COUNTS": "agent_runtime.realm_sync.drift_counts",
    "publish_realm_sync": "agent_runtime.realm_sync.publish",
    "PUBLISHER_TRAILER": "agent_runtime.realm_sync.publish",
    "PULL_APPLIERS": "agent_runtime.realm_sync.pull",
    "pull_realm_sync": "agent_runtime.realm_sync.pull",
    "PullApplier": "agent_runtime.realm_sync.pull",
    "read_lens_recipe_upstream": "agent_runtime.realm_sync.lens_recipe_drift",
    "realm_agent_selection_state": "agent_runtime.realm_sync.artifacts",
    "realm_detail": "agent_runtime.realm_sync.realm_scope",
    "realm_sync_history": "agent_runtime.realm_sync.history",
    "realm_sync_status": "agent_runtime.realm_sync.status",
    "RecordHoldResolveError": "agent_runtime.realm_sync.record_merge",
    "refuse_lens_recipe_door": "agent_runtime.realm_sync.lens_recipe_drift",
    "require_history_version": "agent_runtime.realm_sync.history",
    "reset_preview": "agent_runtime.realm_sync.preview",
    "resolve": "agent_runtime.realm_sync.holds",
    "resolve_hold": "agent_runtime.realm_sync.holds",
    "resolve_realm_sync_artifacts": "agent_runtime.realm_sync.artifacts",
    "set_realm_backup_remote": "agent_runtime.realm_sync.remote",
    "settle_flow_graph_scope_for_realm": "agent_runtime.realm_sync.settle",
    "forget_kept": "agent_runtime.realm_sync.own_skills",
    "kept_skills": "agent_runtime.realm_sync.own_skills",
    "tell_kept": "agent_runtime.realm_sync.own_skills",
    "put_back_interrupted": "agent_runtime.realm_sync.skill_swap",
    "swap_skill_folder": "agent_runtime.realm_sync.skill_swap",
    "skill_store_drift_items": "agent_runtime.realm_sync.drift",
    "store_drift_family_counts": "agent_runtime.realm_sync.drift_counts",
    "store_drift_items": "agent_runtime.realm_sync.drift",
    "waiting_files": "agent_runtime.realm_sync.changes",
    "unpublished_skill_places": "agent_runtime.realm_sync.drift",
    "StoreDriftItem": "agent_runtime.realm_sync.drift_items",
    "sync_artifacts_for_workspace_agent": "agent_runtime.realm_sync.artifacts",
    "text": "agent_runtime.realm_sync.realm_scope",
    "transaction": "agent_runtime.realm_sync.journal",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
