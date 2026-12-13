"""The agent-runtime stores — personas, workspaces, realms, and the historical
run / incident readers (the package map, rule 16).

Entry points and the modules to open, at most three:

* ``WorkspaceStore.set_active`` (``scope_activation``, the CLI) → ``workspaces``
  → ``base`` (the compare-and-set, the pointer write) → ``state_patch_rows``
  (the scope patch).
* A workspace delete is ``workspace_manage.remove_workspace`` (the workspaces
  feature): it writes through ``WorkspaceStore``, ``RealmStore`` and ``ledgers``.
* The agent record's read and write (``AgentStore``, ``ensure_persisted_personas``) are the agents feature's
  (``agent_runtime.agents``); they write through ``base._write_model``.
* The ledger questions (``realm_sync``, ``realm_revert``, ``default_scope``) →
  ``ledgers``.

Modules, lowest layer first (no module imports one above it — W0-G6):

==========  ======  ===========================================================
module      layer   owns
==========  ======  ===========================================================
locations   models  where the runtime's own stores keep their files under the store
                    root (records, pointers, event log, locks, graveyards)
locks       stores  the runtime's named cross-process lock files under the install's
                    lock folder, each held with the configured deadline
events      stores  the event log: ``EventLog`` / ``CachedEventLog`` append and read
                    back, its append lock (``events_lock``) and health, the operator
                    summary each event carries
event_rotation stores  the log's slices: sealing the live slice at the cap, the
                    manifest, logical offsets that survive rotation
event_cursor stores  this store's journal id and a bounded page read after a cursor
store_events stores  ``emit_store_event``: a store write's event and its listeners
ledgers     policy  workspace lifts, ``prune_settled_ledger``,
                    ``ledger_time``, the cap, the two selection normalizers,
                    ``validate_skill_slug`` (the one skill-slug shape check)
base        stores  the model files (``_write_model`` — the ONE writer), the
                    slug / display-name bounds, the active-pointer
                    compare-and-set + its scope patch,
                    ``RunStore``, ``IncidentStore``, ``ACTIVE_RUN_STATES``
realms      stores  ``RealmStore``
workspaces  stores  ``WorkspaceStore``
runtime_config models  the typed ``agent_runtime.*`` config sections (``RuntimeConfig``
                    and its section dataclasses)
json_document models  the versioned JSON document reader: a store file read as
                    ``{schema_version, <collection>: {}}``
read_only_snapshot models  a ``mode=ro`` open of a WAL store in a directory this
                    process cannot write
parse_cache models  the process-wide, mtime-keyed parse cache for hot, idempotent
                    file loads
harness_settings models  the harness's own config keys: ONE reader, under the
                    plugin manifest
file_io     stores  typed-outcome plumbing for per-root store files: ONE authority
file_io_windows stores  the Windows half of ``file_io.narrow_windows_acl``: the
                    DACL, in-process
conflicts   stores  sync-conflict sidecars and the revision check, for every store
                    that has them
state_patch_rows stores  the ``state.patched`` row writer every store appends with:
                    ``delta_patches_enabled`` (the lane's switch + the ROOT-config
                    fault probe), ``emit_state_patch`` (the ONE append) and
                    ``emit_scope_patch`` (the active-scope row ``base`` writes)
state_patch_words policy  the words of a ``state.patched`` row: the ops, the scope row's
                    entity and id, the size budget, the correlation-id fence and
                    ``build_state_patch`` (the 4 KB shrink ladder)
counts      stores  the store's record counts for the status reads
                    (``store_counts_status``) and the runtime schema version
==========  ======  ===========================================================

Inner folders:

* ``config/`` — the ``agent_runtime.*`` config.yaml sections, their loaders and
  the effective-config report (its own sub-door, ``agent_runtime.store.config``;
  the report's two names are served by this door only).
* ``host_store/`` — the host secure-store seam (credentials and chat history on a
  phone, the desktop OS keystore) and ``secret_files``, the credential-file seam the
  upstream fork lines import through this door.

Stores written: the model files under ``paths.store_root()`` (agents,
workspaces, realms, the two active pointers) — ``base._write_model`` only; the
event log's slices, manifest and journal id — ``events`` and ``event_rotation``.

The surface is served lazily (PEP 562, ``lazy_door``): ``base`` reaches the agents feature, whose
modules import this door back, so eager submodule imports would close an import cycle and load the
whole store for a caller that wants one name; a name is imported on first read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself. Four config names (describe_runtime_default_authority,
# load_agent_runtime_config, mission_chat_lean_operative_rules, mission_chat_workdir) are served through the
# config sub-facade, where every caller looked them up at call time before the move.
_LAZY_EXPORTS: dict[str, str] = {
    "_assemble": "agent_runtime.store.state_patch_words",
    "_CORRELATION_ID_RE": "agent_runtime.store.state_patch_words",
    "_dedupe_ids": "agent_runtime.store.base",
    "_emit_active_scope_patch": "agent_runtime.store.base",
    "_event_log_config": "agent_runtime.store.config.sections",
    "_event_view_cache_clear": "agent_runtime.store.events",
    "_file_lock": "agent_runtime.store.locks",
    "_is_oversize_marker": "agent_runtime.store.state_patch_words",
    "_legacy_key": "agent_runtime.store.config.persona_records",
    "_list_models": "agent_runtime.store.base",
    "_mcp_admission_config": "agent_runtime.store.config.sections",
    "_mission_chat_config": "agent_runtime.store.config.sections",
    "_normalize_agent_selection": "agent_runtime.store.ledgers",
    "_oversize_marker": "agent_runtime.store.state_patch_words",
    "_parse_intent_basis": "agent_runtime.store.base",
    "_prune_workspace_lifts": "agent_runtime.store.ledgers",
    "_read_model": "agent_runtime.store.base",
    "_profile_config_paths": "agent_runtime.store.config.loader",
    "_read_model_config": "agent_runtime.store.config.sections",
    "_resolve_activation_write": "agent_runtime.store.base",
    "_root_config_fault": "agent_runtime.store.state_patch_rows",
    "_safe_display_name": "agent_runtime.store.base",
    "_slugify": "agent_runtime.store.base",
    "_top_level_model_authority": "agent_runtime.store.config.loader",
    "_UNRESOLVED": "agent_runtime.store.state_patch_words",
    "_write_model": "agent_runtime.store.base",
    "ACTIVATION_APPLY": "agent_runtime.store.base",
    "ACTIVATION_DUPLICATE": "agent_runtime.store.base",
    "ACTIVATION_SUPERSEDED": "agent_runtime.store.base",
    "active_realm_path": "agent_runtime.store.locations",
    "ACTIVE_RUN_STATES": "agent_runtime.store.base",
    "active_workspace_path": "agent_runtime.store.locations",
    "add_store_event_listener": "agent_runtime.store.store_events",
    "agent_create_lock": "agent_runtime.store.locks",
    "agent_record_write_lock": "agent_runtime.store.locks",
    "AgentRuntimeConfig": "agent_runtime.store.config.schema",
    "ALLOWED": "agent_runtime.store.config.schema",
    "ALLOWED_EVENT_TYPES": "agent_runtime.store.events",
    "apply_activation": "agent_runtime.store.base",
    "archive_conflict_sidecar": "agent_runtime.store.conflicts",
    "archive_lock": "agent_runtime.store.locks",
    "base": "agent_runtime.store.base",
    "batch_landing_lock": "agent_runtime.store.locks",
    "binding": "agent_runtime.store.host_store.binding",
    "board_lock": "agent_runtime.store.locks",
    "build_state_patch": "agent_runtime.store.state_patch_words",
    "cached_by_mtime": "agent_runtime.store.parse_cache",
    "cached_file_sha256": "agent_runtime.store.parse_cache",
    "cached_yaml_file": "agent_runtime.store.parse_cache",
    "CachedEventLog": "agent_runtime.store.events",
    "CORRELATION_ID_KEY": "agent_runtime.store.state_patch_words",
    "CORRELATION_ID_MAX_LEN": "agent_runtime.store.state_patch_words",
    "CURRENT_RUNTIME_SCHEMA_VERSION": "agent_runtime.store.counts",
    "chat_history_admission_lock": "agent_runtime.store.locks",
    "chat_history_mutation_lock": "agent_runtime.store.locks",
    "chat_lane_defer_tools": "agent_runtime.store.config.knobs",
    "chat_lane_restore_toolsets": "agent_runtime.store.config.knobs",
    "chat_root_send_queue_lock": "agent_runtime.store.locks",
    "chat_turn_reservation_lock": "agent_runtime.store.locks",
    "chat_turn_settle_lock": "agent_runtime.store.locks",
    "check_revision": "agent_runtime.store.conflicts",
    "clear_parse_cache": "agent_runtime.store.parse_cache",
    "config": "agent_runtime.store.config",
    "config_entry_declares_persona": "agent_runtime.store.config.persona_records",
    "CoordinatorPermissionConfig": "agent_runtime.store.runtime_config",
    "DEFAULT_DISPATCH_SESSION_POLICY": "agent_runtime.store.runtime_config",
    "default_realm_path": "agent_runtime.store.locations",
    "deleted_archive_dir": "agent_runtime.store.locations",
    "DELETED_ARCHIVE_DIRNAME": "agent_runtime.store.locations",
    "DELETED_WORKSPACE_LEDGER_CAP": "agent_runtime.store.ledgers",
    "delta_patches_enabled": "agent_runtime.store.state_patch_rows",
    "derived_cache_dir": "agent_runtime.store.locations",
    "DERIVED_CACHE_DIRNAME": "agent_runtime.store.locations",
    "describe_runtime_default_authority": "agent_runtime.store.config",
    "desktop": "agent_runtime.store.host_store.desktop",
    "DiskTier": "agent_runtime.store.parse_cache",
    "DISPATCH_SESSION_POLICIES": "agent_runtime.store.runtime_config",
    "effective_config_summary": "agent_runtime.store.config.report",
    "emit_scope_patch": "agent_runtime.store.state_patch_rows",
    "emit_state_patch": "agent_runtime.store.state_patch_rows",
    "emit_store_event": "agent_runtime.store.store_events",
    "event_cursor": "agent_runtime.store.event_cursor",
    "event_log_health": "agent_runtime.store.events",
    "event_rotation": "agent_runtime.store.event_rotation",
    "event_summary_missing": "agent_runtime.store.events",
    "EventLog": "agent_runtime.store.events",
    "events": "agent_runtime.store.events",
    "events_archive_dir": "agent_runtime.store.locations",
    "events_journal_path": "agent_runtime.store.locations",
    "events_manifest_path": "agent_runtime.store.locations",
    "events_path": "agent_runtime.store.locations",
    "FALLBACK_DELTA_PATCHES": "agent_runtime.store.runtime_config",
    "file_io": "agent_runtime.store.file_io",
    "file_io_windows": "agent_runtime.store.file_io_windows",
    "flush_disk_tiers": "agent_runtime.store.parse_cache",
    "FOLDABLE_PATCH_OPS": "agent_runtime.store.state_patch_words",
    "guard_no_conflict": "agent_runtime.store.conflicts",
    "harness_root_config_path": "agent_runtime.store.config.loader",
    "harness_setting": "agent_runtime.store.harness_settings",
    "harness_settings": "agent_runtime.store.harness_settings",
    "HostStoreError": "agent_runtime.store.host_store.binding",
    "incident_path": "agent_runtime.store.locations",
    "incidents_dir": "agent_runtime.store.locations",
    "IncidentStore": "agent_runtime.store.base",
    "knobs": "agent_runtime.store.config.knobs",
    "ledger_time": "agent_runtime.store.ledgers",
    "ledgers": "agent_runtime.store.ledgers",
    "LEGACY_PERSONA_TOOLSETS_KEY": "agent_runtime.store.config.persona_records",
    "lift_deleted_workspace": "agent_runtime.store.ledgers",
    "load_agent_runtime_config": "agent_runtime.store.config",
    "load_root_runtime_config": "agent_runtime.store.config.loader",
    "loader": "agent_runtime.store.config.loader",
    "lock_dir": "agent_runtime.store.locations",
    "locks": "agent_runtime.store.locks",
    "MACHINE_DEFAULT_FIELDS": "agent_runtime.store.config.persona_records",
    "MCP_ADMISSION_MAX_TOOL_CALLS_CEILING": "agent_runtime.store.config.schema",
    "McpAdmissionConfig": "agent_runtime.store.runtime_config",
    "merge_persisted_personas": "agent_runtime.store.config.persona_records",
    "mission_chat_clarify_token_binding": "agent_runtime.store.config.knobs",
    "mission_chat_compaction_threshold_tokens": "agent_runtime.store.config.knobs",
    "mission_chat_default_max_seconds": "agent_runtime.store.config.knobs",
    "mission_chat_dispatch_max_concurrent": "agent_runtime.store.config.knobs",
    "mission_chat_dispatch_max_seconds": "agent_runtime.store.config.knobs",
    "mission_chat_dispatch_session_policy": "agent_runtime.store.config.knobs",
    "mission_chat_lean_operative_rules": "agent_runtime.store.config",
    "MISSION_CHAT_MAX_MAX_SECONDS": "agent_runtime.store.config.schema",
    "MISSION_CHAT_MIN_MAX_SECONDS": "agent_runtime.store.config.schema",
    "mission_chat_workdir": "agent_runtime.store.config",
    "MissionChatConfig": "agent_runtime.store.runtime_config",
    "narrow_windows_acl": "agent_runtime.store.file_io",
    "NEW_PER_DISPATCH": "agent_runtime.store.runtime_config",
    "normalize_correlation_id": "agent_runtime.store.state_patch_words",
    "normalize_dispatch_session_policy": "agent_runtime.store.config.schema",
    "normalize_redaction_mode": "agent_runtime.store.config.schema",
    "OBSERVE": "agent_runtime.store.config.schema",
    "office_lock": "agent_runtime.store.locks",
    "on_disk_tier_dirty": "agent_runtime.store.parse_cache",
    "operator_event_summary": "agent_runtime.store.events",
    "OPERATOR_SUMMARY_EVENT_TYPES": "agent_runtime.store.events",
    "os_error_reason": "agent_runtime.store.file_io",
    "OutsideStoreRoot": "agent_runtime.store.host_store.binding",
    "OVERRIDE_STATE_REDUNDANT": "agent_runtime.store.config.loader",
    "OVERRIDE_STATE_SHADOWING": "agent_runtime.store.config.loader",
    "park_conflict_sidecar": "agent_runtime.store.conflicts",
    "parse_cache": "agent_runtime.store.parse_cache",
    "PATCH_ENVELOPE_HEADROOM_BYTES": "agent_runtime.store.state_patch_words",
    "PATCH_OP_REFRESH": "agent_runtime.store.state_patch_words",
    "PATCH_OP_REMOVE": "agent_runtime.store.state_patch_words",
    "PATCH_OP_UPSERT": "agent_runtime.store.state_patch_words",
    "PATCH_VALUE_BUDGET_BYTES": "agent_runtime.store.state_patch_words",
    "persona_chat_instance_lock": "agent_runtime.store.locks",
    "persona_chat_mint_lock": "agent_runtime.store.locks",
    "persona_records_from_config": "agent_runtime.store.config.persona_records",
    "PersonaChatConfig": "agent_runtime.store.runtime_config",
    "PLUGIN_ID": "agent_runtime.store.harness_settings",
    "prepare_windows_replace": "agent_runtime.store.file_io",
    "prune_settled_ledger": "agent_runtime.store.ledgers",
    "read_after": "agent_runtime.store.event_cursor",
    "read_json_object": "agent_runtime.store.file_io",
    "read_model_json": "agent_runtime.store.base",
    "read_only_snapshot": "agent_runtime.store.read_only_snapshot",
    "read_pointer": "agent_runtime.store.base",
    "read_raw_text": "agent_runtime.store.file_io",
    "read_sync_baseline": "agent_runtime.store.json_document",
    "read_versioned_document": "agent_runtime.store.json_document",
    "ReadModelConfig": "agent_runtime.store.runtime_config",
    "realm_path": "agent_runtime.store.locations",
    "realm_repo_folders_lock": "agent_runtime.store.locks",
    "realms": "agent_runtime.store.realms",
    "realms_dir": "agent_runtime.store.locations",
    "RealmStore": "agent_runtime.store.realms",
    "record_deleted_workspace": "agent_runtime.store.ledgers",
    "redaction_mode": "agent_runtime.store.config.knobs",
    "redaction_observe_enabled": "agent_runtime.store.config.knobs",
    "require": "agent_runtime.store.host_store.binding",
    "resolve_mission_chat_dispatch_max_seconds": "agent_runtime.store.config.knobs",
    "resolve_mission_chat_max_seconds": "agent_runtime.store.config.knobs",
    "resolve_mission_chat_turn_seconds": "agent_runtime.store.config.knobs",
    "ROOT_ONLY_CONFIG_KEYS": "agent_runtime.store.config.schema",
    "run_path": "agent_runtime.store.locations",
    "runs_dir": "agent_runtime.store.locations",
    "RunStore": "agent_runtime.store.base",
    "RuntimeConfig": "agent_runtime.store.runtime_config",
    "scan_misplaced_root_only_keys": "agent_runtime.store.config.loader",
    "scheduler_max_parallel": "agent_runtime.store.config.knobs",
    "SCOPE_ENTITY": "agent_runtime.store.state_patch_words",
    "SCOPE_PATCH_ID": "agent_runtime.store.state_patch_words",
    "secret_files": "agent_runtime.store.host_store.secret_files",
    "SECTION_PARSERS": "agent_runtime.store.config.sections",
    "SETTINGS_PATH": "agent_runtime.store.harness_settings",
    "SHIPPED_DELTA_PATCHES": "agent_runtime.store.runtime_config",
    "skill_sources_for": "agent_runtime.store.config.persona_records",
    "slot_worktrees_lock": "agent_runtime.store.locks",
    "STATE_PATCHED_EVENT_TYPE": "agent_runtime.store.state_patch_words",
    "STICKY": "agent_runtime.store.runtime_config",
    "store_events": "agent_runtime.store.store_events",
    "store_counts_status": "agent_runtime.store.counts",
    "store_lock": "agent_runtime.store.file_io",
    "STRICT": "agent_runtime.store.config.schema",
    "TerminalEnvelopeConfig": "agent_runtime.store.runtime_config",
    "unbind_host_store": "agent_runtime.store.host_store.binding",
    "validate_runtime_config": "agent_runtime.store.config.report",
    "validate_skill_slug": "agent_runtime.store.ledgers",
    "WINDOWS_STORE_GRANT": "agent_runtime.store.file_io",
    "workspace_create_lock": "agent_runtime.store.locks",
    "workspace_lift_is_active": "agent_runtime.store.ledgers",
    "workspace_path": "agent_runtime.store.locations",
    "workspace_realm_assign_lock": "agent_runtime.store.locks",
    "workspaces": "agent_runtime.store.workspaces",
    "workspaces_dir": "agent_runtime.store.locations",
    "WorkspaceStore": "agent_runtime.store.workspaces",
    "write_secure_json": "agent_runtime.store.file_io",
    "write_sync_baseline": "agent_runtime.store.json_document",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
