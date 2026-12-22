"""The agent-runtime stores — personas, workspaces, realms, and the historical
run / incident readers (the package map, rule 16).

Entry points and the modules to open, at most three:

* ``WorkspaceStore.set_active`` (``scope_activation``, the CLI) → ``workspaces``
  → ``base`` (the compare-and-set, the pointer write).
* A workspace delete is ``workspace_manage.remove_workspace`` (the workspaces
  feature): it writes through ``WorkspaceStore``, ``RealmStore`` and ``ledgers``.
* The agent record's read and write (``AgentStore``, ``ensure_persisted_personas``) are the agents feature's
  (``agent_runtime.agents``); they write through ``base._write_model``.
* The ledger questions (``realm_sync``, ``realm_revert``, ``default_scope``) →
  ``ledgers``.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``locations``: where the runtime's own stores keep their files under the store root: workspace and realm records,
  active pointers, runs, incidents, the event log, locks and graveyards.
- ``json_document``: reads and writes a versioned store file shaped ``{schema_version, <collection>: {}}`` and its
  sync baseline.
- ``parse_cache``: the cross-process disk tier under the file memo (vocabulary's ``file_memo``), and its flush.

Policy:

- ``ledgers``: the realm ledger rules: deleted-workspace lifts, the settled-first prune, the ledger time stamp, the
  agent selection normalizer and the one skill-slug shape check.
- ``correlation_ids``: the correlation-id grammar every event payload and RPC boundary shares, and the normalizer
  that fences it.

Stores:

- ``locks``: the runtime's named cross-process lock files under the install's lock folder, each held with the
  configured deadline.
- ``event_summary``: the operator summary each event carries: a redaction-safe ``summary`` (and a ``run.progress``
  event id) stamped on append.
- ``event_record``: one event-log line's record shape, decoded and read back; replay callers see gaps.
- ``chat_facts``: plain reads of what the chat stores record (the turn journal, the busy-root send queue, the accept receipts, the running rooms' seats) for code below the chat features.
- ``session_owner``: what the session owner of this runtime root is running now, asked of the owner.
- ``events``: the plain event log: append and read back, its append lock, its rotation cap and its health.
- ``cached_event_log``: ``CachedEventLog``, a build's reads served from one process-wide, incrementally refreshed
  view of the log's lines and its id-token index.
- ``event_rotation``: seals the event log's live slice at its size cap, keeps the manifest and offsets valid
  across rotation, and walks the committed lines from a logical offset.
- ``event_cursor``: this store's journal id and a bounded page of events read after a durable cursor.
- ``event_watermark``: where the event log ends now and when that was read, the watermark a read is taken at
  (never a fabricated 0).
- ``store_events``: the one way a store write appends its domain event and tells its listeners.
- ``owner``: the store feature's live state in one serve scope: the store bus's listeners (``vocabulary.serve_scope``).
- ``base``: reads and writes the model files (``_write_model`` is the one writer), the active-pointer
  compare-and-set, and the run and incident stores.
- ``realms``: ``RealmStore``: creates, saves, archives and activates realms and binds their server and agent
  publish selection.
- ``workspaces``: ``WorkspaceStore``: creates, saves, renames, archives and activates workspaces and adds or removes
  their agents.
- ``conflicts``: sync-conflict sidecars (guard, archive, park) and the revision check, for every store that has
  them.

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
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_event_view_cache_clear": "agent_runtime.store.cached_event_log",
    "_file_lock": "agent_runtime.store.locks",
    "_list_models": "agent_runtime.store.base",
    "_read_model": "agent_runtime.store.base",
    "_resolve_activation_write": "agent_runtime.store.base",
    "_write_model": "agent_runtime.store.base",
    "ACTIVATION_APPLY": "agent_runtime.store.base",
    "ACTIVATION_DUPLICATE": "agent_runtime.store.base",
    "ACTIVATION_SUPERSEDED": "agent_runtime.store.base",
    "active_realm_path": "agent_runtime.store.locations",
    "active_workspace_path": "agent_runtime.store.locations",
    "add_store_event_listener": "agent_runtime.store.store_events",
    "announce_store_change": "agent_runtime.store.store_events",
    "agent_create_lock": "agent_runtime.store.locks",
    "agent_record_write_lock": "agent_runtime.store.locks",
    "agent_staffing_lock": "agent_runtime.store.locks",
    "agent_staffing_locks": "agent_runtime.store.locks",
    "ALLOWED_EVENT_TYPES": "agent_runtime.store.events",
    "apply_activation": "agent_runtime.store.base",
    "archive_conflict_sidecar": "agent_runtime.store.conflicts",
    "archive_lock": "agent_runtime.store.locks",
    "base": "agent_runtime.store.base",
    "batch_landing_lock": "agent_runtime.store.locks",
    "board_lock": "agent_runtime.store.locks",
    "workspace_writer_lock": "agent_runtime.store.locks",
    "CachedEventLog": "agent_runtime.store.cached_event_log",
    "CORRELATION_ID_KEY": "agent_runtime.store.correlation_ids",
    "CORRELATION_ID_MAX_LEN": "agent_runtime.store.correlation_ids",
    "chat_history_admission_lock": "agent_runtime.store.locks",
    "chat_history_mutation_lock": "agent_runtime.store.locks",
    "chat_root_send_queue_lock": "agent_runtime.store.locks",
    "chat_root_config_lock": "agent_runtime.store.locks",
    "chat_turn_reservation_lock": "agent_runtime.store.locks",
    "CHAT_ROOT_SEND_QUEUE_DIRNAME": "agent_runtime.store.chat_facts",
    "CHAT_TURN_RESERVATIONS_DIRNAME": "agent_runtime.store.chat_facts",
    "MISSION_CHAT_STEER_DIRNAME": "agent_runtime.store.chat_facts",
    "RUNNING_ROOM_PHASE": "agent_runtime.store.chat_facts",
    "OwnerChat": "agent_runtime.store.session_owner",
    "OwnerWork": "agent_runtime.store.session_owner",
    "OwnerHere": "agent_runtime.store.session_owner",
    "owner_in_this_process": "agent_runtime.store.session_owner",
    "owner_runs_here": "agent_runtime.store.session_owner",
    "chat_of_session_key": "agent_runtime.store.session_owner",
    "owner_homes": "agent_runtime.store.session_owner",
    "owner_profile_home": "agent_runtime.store.session_owner",
    "owner_runs_chat": "agent_runtime.store.session_owner",
    "owner_work": "agent_runtime.store.session_owner",
    "turn_name": "agent_runtime.store.session_owner",
    "TURN_JOURNAL_DIRNAME": "agent_runtime.store.chat_facts",
    "instances_in_turn": "agent_runtime.store.chat_facts",
    "last_turn_started_by_instance": "agent_runtime.store.chat_facts",
    "read_turn_journal": "agent_runtime.store.chat_facts",
    "running_room_seats": "agent_runtime.store.chat_facts",
    "send_queue_has_entries": "agent_runtime.store.chat_facts",
    "start_claimed_instances": "agent_runtime.store.chat_facts",
    "turn_journal_files": "agent_runtime.store.chat_facts",
    "check_revision": "agent_runtime.store.conflicts",
    "clear_parse_cache": "agent_runtime.store.parse_cache",
    "default_realm_path": "agent_runtime.store.locations",
    "deleted_archive_dir": "agent_runtime.store.locations",
    "DELETED_ARCHIVE_DIRNAME": "agent_runtime.store.locations",
    "DELETED_WORKSPACE_LEDGER_CAP": "agent_runtime.store.ledgers",
    "derived_cache_dir": "agent_runtime.store.locations",
    "DERIVED_CACHE_DIRNAME": "agent_runtime.store.locations",
    "DiskTier": "agent_runtime.store.parse_cache",
    "emit_store_event": "agent_runtime.store.store_events",
    "event_cursor": "agent_runtime.store.event_cursor",
    "event_log_health": "agent_runtime.store.events",
    "event_rotation": "agent_runtime.store.event_rotation",
    "EventLog": "agent_runtime.store.events",
    "events": "agent_runtime.store.events",
    "events_archive_dir": "agent_runtime.store.locations",
    "events_journal_path": "agent_runtime.store.locations",
    "events_manifest_path": "agent_runtime.store.locations",
    "events_path": "agent_runtime.store.locations",
    "events_watermark": "agent_runtime.store.event_watermark",
    "flush_disk_tiers": "agent_runtime.store.parse_cache",
    "guard_no_conflict": "agent_runtime.store.conflicts",
    "ledger_time": "agent_runtime.store.ledgers",
    "ledgers": "agent_runtime.store.ledgers",
    "lift_deleted_workspace": "agent_runtime.store.ledgers",
    "lock_dir": "agent_runtime.store.locations",
    "locks": "agent_runtime.store.locks",
    "normalize_correlation_id": "agent_runtime.store.correlation_ids",
    "office_lock": "agent_runtime.store.locks",
    "on_disk_tier_dirty": "agent_runtime.store.parse_cache",
    "operator_event_summary": "agent_runtime.store.event_summary",
    "OPERATOR_SUMMARY_EVENT_TYPES": "agent_runtime.store.event_summary",
    "park_conflict_sidecar": "agent_runtime.store.conflicts",
    "parse_cache": "agent_runtime.store.parse_cache",
    "persona_chat_instance_lock": "agent_runtime.store.locks",
    "persona_chat_mint_lock": "agent_runtime.store.locks",
    "prune_settled_ledger": "agent_runtime.store.ledgers",
    "read_after": "agent_runtime.store.event_cursor",
    "read_model_json": "agent_runtime.store.base",
    "read_pointer": "agent_runtime.store.base",
    "read_sync_baseline": "agent_runtime.store.json_document",
    "read_versioned_document": "agent_runtime.store.json_document",
    "realm_path": "agent_runtime.store.locations",
    "realm_repo_folders_lock": "agent_runtime.store.locks",
    "realms": "agent_runtime.store.realms",
    "realms_dir": "agent_runtime.store.locations",
    "RealmStore": "agent_runtime.store.realms",
    "record_deleted_workspace": "agent_runtime.store.ledgers",
    "slot_worktrees_lock": "agent_runtime.store.locks",
    "store_events": "agent_runtime.store.store_events",
    "validate_skill_slug": "agent_runtime.store.ledgers",
    "workspace_create_lock": "agent_runtime.store.locks",
    "workspace_lift_is_active": "agent_runtime.store.ledgers",
    "workspace_path": "agent_runtime.store.locations",
    "realm_write_lock": "agent_runtime.store.locks",
    "workspace_realm_assign_lock": "agent_runtime.store.locks",
    "workspaces": "agent_runtime.store.workspaces",
    "workspaces_dir": "agent_runtime.store.locations",
    "WorkspaceStore": "agent_runtime.store.workspaces",
    "write_side_file": "agent_runtime.store.json_document",
    "write_sync_baseline": "agent_runtime.store.json_document",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
