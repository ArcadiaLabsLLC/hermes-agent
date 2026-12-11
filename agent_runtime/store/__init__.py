"""The agent-runtime stores — personas, workspaces, realms, and the historical
run / incident readers (the package map, rule 16).

Entry points and the modules to open, at most three:

* ``WorkspaceStore.set_active`` (``scope_activation``, the CLI) → ``workspaces``
  → ``base`` (the compare-and-set, the pointer write, the scope patch).
* ``WorkspaceStore.delete`` → ``workspaces`` → ``realms`` (membership + ledger
  save) → ``base``; ``board_store`` is an inbound package.
* ``RealmStore.tombstone_skill`` (``skills delete``) → ``realms`` → ``ledgers``
  → ``base``.
* ``AgentStore.save`` (``ensure_persisted_personas``, ``agent create``) → ``base``.
* The ledger questions (``realm_sync``, ``realm_revert``, ``default_scope``) →
  ``ledgers``.

Modules, lowest layer first (no module imports one above it — W0-G6):

==========  ======  ===========================================================
module      layer   owns
==========  ======  ===========================================================
locks       stores  the runtime's named cross-process lock files under the install's
                    lock folder, each held with the configured deadline
events      stores  the event log: ``EventLog`` / ``CachedEventLog`` append and read
                    back, its append lock (``events_lock``) and health, the operator
                    summary each event carries
event_rotation stores  the log's slices: sealing the live slice at the cap, the
                    manifest, logical offsets that survive rotation
event_cursor stores  this store's journal id and a bounded page read after a cursor
store_events stores  ``emit_store_event``: a store write's event and its listeners
ledgers     policy  skill tombstones, workspace lifts, ``prune_settled_ledger``,
                    ``ledger_time``, the two caps, the two selection normalizers
base        stores  the model files (``_write_model`` — the ONE writer), the
                    slug / display-name bounds, the active-pointer
                    compare-and-set + its scope patch, ``AgentStore``,
                    ``RunStore``, ``IncidentStore``, ``ACTIVE_RUN_STATES``
realms      stores  ``RealmStore``
workspaces  stores  ``WorkspaceStore`` (imports ``realms`` for the delete cascade)
==========  ======  ===========================================================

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
    "_dedupe_ids": "agent_runtime.store.base",
    "_emit_active_scope_patch": "agent_runtime.store.base",
    "_event_view_cache_clear": "agent_runtime.store.events",
    "_file_lock": "agent_runtime.store.locks",
    "_list_models": "agent_runtime.store.base",
    "_normalize_agent_selection": "agent_runtime.store.ledgers",
    "_normalize_skill_selection": "agent_runtime.store.ledgers",
    "_parse_intent_basis": "agent_runtime.store.base",
    "_prune_skill_tombstones": "agent_runtime.store.ledgers",
    "_prune_workspace_lifts": "agent_runtime.store.ledgers",
    "_read_model": "agent_runtime.store.base",
    "_resolve_activation_write": "agent_runtime.store.base",
    "_safe_display_name": "agent_runtime.store.base",
    "_slugify": "agent_runtime.store.base",
    "_write_model": "agent_runtime.store.base",
    "ACTIVATION_APPLY": "agent_runtime.store.base",
    "ACTIVATION_DUPLICATE": "agent_runtime.store.base",
    "ACTIVATION_SUPERSEDED": "agent_runtime.store.base",
    "ACTIVE_RUN_STATES": "agent_runtime.store.base",
    "active_skill_tombstones": "agent_runtime.store.ledgers",
    "add_store_event_listener": "agent_runtime.store.store_events",
    "agent_create_lock": "agent_runtime.store.locks",
    "agent_record_write_lock": "agent_runtime.store.locks",
    "AgentStore": "agent_runtime.store.base",
    "ALLOWED_EVENT_TYPES": "agent_runtime.store.events",
    "apply_activation": "agent_runtime.store.base",
    "archive_lock": "agent_runtime.store.locks",
    "base": "agent_runtime.store.base",
    "batch_landing_lock": "agent_runtime.store.locks",
    "board_lock": "agent_runtime.store.locks",
    "CachedEventLog": "agent_runtime.store.events",
    "chat_history_admission_lock": "agent_runtime.store.locks",
    "chat_history_mutation_lock": "agent_runtime.store.locks",
    "chat_root_send_queue_lock": "agent_runtime.store.locks",
    "chat_turn_reservation_lock": "agent_runtime.store.locks",
    "chat_turn_settle_lock": "agent_runtime.store.locks",
    "DELETED_WORKSPACE_LEDGER_CAP": "agent_runtime.store.ledgers",
    "emit_store_event": "agent_runtime.store.store_events",
    "event_cursor": "agent_runtime.store.event_cursor",
    "event_log_health": "agent_runtime.store.events",
    "event_rotation": "agent_runtime.store.event_rotation",
    "event_summary_missing": "agent_runtime.store.events",
    "EventLog": "agent_runtime.store.events",
    "events": "agent_runtime.store.events",
    "IncidentStore": "agent_runtime.store.base",
    "ledger_time": "agent_runtime.store.ledgers",
    "ledgers": "agent_runtime.store.ledgers",
    "lift_deleted_workspace": "agent_runtime.store.ledgers",
    "listing": "agent_runtime.store.listing",
    "locks": "agent_runtime.store.locks",
    "office_lock": "agent_runtime.store.locks",
    "operator_event_summary": "agent_runtime.store.events",
    "OPERATOR_SUMMARY_EVENT_TYPES": "agent_runtime.store.events",
    "persona_chat_instance_lock": "agent_runtime.store.locks",
    "persona_chat_mint_lock": "agent_runtime.store.locks",
    "prune_settled_ledger": "agent_runtime.store.ledgers",
    "read_after": "agent_runtime.store.event_cursor",
    "read_model_json": "agent_runtime.store.base",
    "read_pointer": "agent_runtime.store.base",
    "realm_repo_folders_lock": "agent_runtime.store.locks",
    "realms": "agent_runtime.store.realms",
    "RealmStore": "agent_runtime.store.realms",
    "record_deleted_workspace": "agent_runtime.store.ledgers",
    "rows": "agent_runtime.store.rows",
    "RunStore": "agent_runtime.store.base",
    "SKILL_TOMBSTONE_LEDGER_CAP": "agent_runtime.store.ledgers",
    "skill_tombstone_matches": "agent_runtime.store.ledgers",
    "skill_tombstoned": "agent_runtime.store.ledgers",
    "slot_worktrees_lock": "agent_runtime.store.locks",
    "store_events": "agent_runtime.store.store_events",
    "workspace_create_lock": "agent_runtime.store.locks",
    "workspace_lift_is_active": "agent_runtime.store.ledgers",
    "workspace_realm_assign_lock": "agent_runtime.store.locks",
    "workspaces": "agent_runtime.store.workspaces",
    "WorkspaceStore": "agent_runtime.store.workspaces",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
