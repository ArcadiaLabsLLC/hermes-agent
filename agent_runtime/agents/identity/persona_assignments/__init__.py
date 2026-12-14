"""The persona-assignment package — the package map (program rule 16).

Entry points (what calls in): ``PersonaInstanceStore`` (the roster store every
persona lane reads and writes) and the identity helpers most of the tree takes —
``canonical_persona_instance_id``, ``persona_instance_id_for``,
``persona_chat_session_id_for``, ``persona_instance_display_name``,
``normalize_persona_id``, ``safe_assignment_token`` / ``safe_assignment_text``
(those two now live in ``agent_runtime.vocabulary.serde``; re-exported here).

The store is COMPOSED: ``store`` holds the row I/O and the class, and each lane
module holds one verb family as functions over the store, bound onto the class
as methods (``PersonaInstanceStore.open_chat is chat_binding.open_chat``), so a
caller — or a test patching a class attribute — sees the class it always saw.

Modules, lowest layer first (no module imports one above it — W0-G6):

==============  ======  ========================================================
module          layer   owns
==============  ======  ========================================================
vocabulary      models  chat modes and the typed reasons the lane spends
errors          models  the store's three refusals
profile         policy  model / effort / skill-override validation
identity        policy  id derivations, chat-session ids and owners (no store)
summary         policy  wire summaries and tool-visibility detail
visibility      stores  complete sharing roster and private archive identities
scan            stores  whole-roster scans, unreadable-row ledger, presence probe
retire_archive  stores  the ``*_retire`` batch layout and the row move into a batch
retired_ids     stores  the retired-id set, the tombstone predicate and its row
retire_receipt  stores  the retire receipt: its path, write and read
retire_office   stores  the office half of a retire (archive placed actors)
retire          stores  the retire verb
steering        stores  the parent-set lane and its acyclic commit
replicate       stores  the realm-sync replication door
repair          stores  steering and chat-binding repairs
chat_moves      stores  the ledger of saved chats moved to another instance
chat_binding    stores  open / refuse / clear / roll back a chat binding
profile_writes  stores  ``update_profile`` / ``set_backing_profile``
store           stores  ``PersonaInstanceStore``: rows, mint, events, bindings
lookups         stores  identity answers that read the roster
==============  ======  ========================================================

The assignment state sets and ``ACTIVE_LANE_STATES`` live in
``agent_runtime.vocabulary.states``, beside the worker states they overlap.

Stores written: ``persona_instances_dir()`` (agents) (instance rows), the ``*_retire`` archive
batches and their receipts, and the event log.

Every name an importer takes from ``agent_runtime.agents.identity.persona_assignments`` is
re-exported below, so no importer changes with the package.
"""

from __future__ import annotations

from agent_runtime.vocabulary import looks_like_persona_instance_id, PERSONA_INSTANCE_ID_PREFIX

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token, safe_optional_token

from agent_runtime.vocabulary import ACTIVE_ASSIGNMENT_STATES, TERMINAL_ASSIGNMENT_STATES

from agent_runtime.chat_tools import resolve_tool_visibility

from agent_runtime.agents.identity.persona_assignments.vocabulary import CHAT_BINDING_CLEARED_REASON_DELETED, PERSONA_ROWS_UNREADABLE

from agent_runtime.agents.identity.persona_assignments.errors import AgentNotPlacedError, PersonaInstanceRetireError, RetiredPersonaInstanceError, StaleModelOverrideWrite

from agent_runtime.agents.identity.persona_assignments.profile import safe_skill_overrides

from agent_runtime.agents.identity.persona_assignments.identity import canonical_chat_instance_id, canonical_persona_instance_id, chat_session_is_foreign_to_instance, chat_session_owner_instance_id, is_machine_local_instance, normalize_persona_id, persona_chat_session_id_for, persona_instance_id_for, persona_instance_id_for_placement, _display_name_for_template, _normalize_instance_source_persona, _profile_id_for_persona_or_template

from agent_runtime.agents.identity.persona_assignments.summary import active_persona_instance_agent_summaries, persona_instance_summary, persona_instance_tool_detail, PERSONA_INSTANCE_VISIBILITY_FIELDS, persona_instance_visibility_ref, profile_visibility_persona

from agent_runtime.agents.identity.persona_assignments.scan import PersonaInstanceScan, PersonaScanRefusal

from agent_runtime.agents.identity.persona_assignments.retire_receipt import retire_receipt_path, RETIRE_RECEIPTS_DIRNAME

from agent_runtime.agents.identity.persona_assignments.retired_ids import retired_persona_instance_ids

from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

from agent_runtime.agents.identity.persona_assignments.lookups import chat_session_owner_persona, normalize_persona_or_template_id, persona_id_from_instance_id, persona_instance_display_name, personas_equal, placed_instance_for, resolve_default_chat_session_id_for_instance, sender_scope_workspace_id

__layer__ = "stores"

__all__ = [
    "ACTIVE_ASSIGNMENT_STATES",
    "CHAT_BINDING_CLEARED_REASON_DELETED",
    "PERSONA_INSTANCE_ID_PREFIX",
    "PERSONA_INSTANCE_VISIBILITY_FIELDS",
    "PERSONA_ROWS_UNREADABLE",
    "RETIRE_RECEIPTS_DIRNAME",
    "TERMINAL_ASSIGNMENT_STATES",
    "AgentNotPlacedError",
    "PersonaInstanceRetireError",
    "PersonaInstanceScan",
    "PersonaInstanceStore",
    "PersonaScanRefusal",
    "RetiredPersonaInstanceError",
    "StaleModelOverrideWrite",
    "_display_name_for_template",
    "_normalize_instance_source_persona",
    "_profile_id_for_persona_or_template",
    "active_persona_instance_agent_summaries",
    "canonical_chat_instance_id",
    "canonical_persona_instance_id",
    "chat_session_is_foreign_to_instance",
    "chat_session_owner_instance_id",
    "chat_session_owner_persona",
    "is_machine_local_instance",
    "looks_like_persona_instance_id",
    "normalize_persona_id",
    "normalize_persona_or_template_id",
    "persona_chat_session_id_for",
    "persona_id_from_instance_id",
    "persona_instance_display_name",
    "persona_instance_id_for",
    "persona_instance_id_for_placement",
    "persona_instance_summary",
    "persona_instance_tool_detail",
    "persona_instance_visibility_ref",
    "personas_equal",
    "placed_instance_for",
    "profile_visibility_persona",
    "resolve_default_chat_session_id_for_instance",
    "resolve_tool_visibility",
    "retire_receipt_path",
    "retired_persona_instance_ids",
    "safe_assignment_text",
    "safe_assignment_token",
    "safe_optional_token",
    "safe_skill_overrides",
    "sender_scope_workspace_id",
]
