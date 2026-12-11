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
workspaces, realms, the two active pointers) — ``base._write_model`` only.
"""

from __future__ import annotations

from agent_runtime.store.locks import (  # the package's export floor
    _file_lock,
    agent_create_lock,
    agent_record_write_lock,
    archive_lock,
    batch_landing_lock,
    board_lock,
    chat_history_admission_lock,
    chat_history_mutation_lock,
    chat_root_send_queue_lock,
    chat_turn_reservation_lock,
    chat_turn_settle_lock,
    office_lock,
    persona_chat_instance_lock,
    persona_chat_mint_lock,
    realm_repo_folders_lock,
    slot_worktrees_lock,
    workspace_create_lock,
    workspace_realm_assign_lock,
)
from agent_runtime.store.ledgers import (  # the package's export floor
    active_skill_tombstones,
    DELETED_WORKSPACE_LEDGER_CAP,
    ledger_time,
    lift_deleted_workspace,
    prune_settled_ledger,
    record_deleted_workspace,
    SKILL_TOMBSTONE_LEDGER_CAP,
    skill_tombstone_matches,
    skill_tombstoned,
    workspace_lift_is_active,
    _normalize_agent_selection,
    _normalize_skill_selection,
    _prune_skill_tombstones,
    _prune_workspace_lifts,
)
from agent_runtime.store.base import (  # the package's export floor
    ACTIVATION_APPLY,
    ACTIVATION_DUPLICATE,
    ACTIVATION_SUPERSEDED,
    ACTIVE_RUN_STATES,
    AgentStore,
    apply_activation,
    IncidentStore,
    read_model_json,
    read_pointer,
    RunStore,
    _dedupe_ids,
    _emit_active_scope_patch,
    _list_models,
    _parse_intent_basis,
    _read_model,
    _resolve_activation_write,
    _safe_display_name,
    _slugify,
    _write_model,
)
from agent_runtime.store.realms import (  # the package's export floor
    RealmStore,
)
from agent_runtime.store.workspaces import (  # the package's export floor
    WorkspaceStore,
)

__layer__ = "stores"
