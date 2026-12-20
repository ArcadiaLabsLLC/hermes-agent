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

Models:

- ``vocabulary``: the typed reasons the lane spends.
- ``errors``: the store's refusals: a stale model-override write, a refused retire, an agent not placed and a write
  against a retired instance.

Policy:

- ``profile``: validates an instance's model, reasoning-effort and skill overrides before ``update_profile`` writes them.
- ``identity``: derives persona and instance ids, the canonical chat-session ids and which instance owns a chat
  session, without reading the store.
- ``instance_kind``: what kind of seat an instance is (placed, a profile's own channel, the retired hidden copy),
  read from its id and its agent, and whether it is machine-local.
- ``summary``: builds the wire summaries of instances and assignments the snapshot and status lanes ship, and the
  tool-visibility detail.

Stores:

- ``visibility``: scans the complete instance roster, archived identities included, for one sharing decision.
- ``scan``: whole-roster scans that report what they could not read, the unreadable-row ledger and the
  session-presence probe.
- ``retire_archive``: the ``*_retire`` batch layout and the move that puts a live instance row into a batch.
- ``retired_ids``: which instance ids are retired, the tombstone check, and the row a retired instance had.
- ``retire_receipt``: writes a retire's outcome beside its tombstone and reads it back for a replay.
- ``retire_office``: the office half of a retire: archives every office actor placed for the retiring instance.
- ``retire``: the retire verb: refuses a working agent, archives its row, takes its actors off the canvas and keeps
  the receipt.
- ``steering``: sets, adds, removes and clears an instance's parent agents, committing only a graph that stays
  acyclic.
- ``replicate``: the realm-sync door onto the roster: mints or refreshes a replica from a peer's row, retires or
  parks it, applies peer steering.
- ``repair``: repairs the roster: steering edges naming missing instances, chat bindings whose session is gone, and
  task-bound rows.
- ``chat_moves``: the ledger of saved chats moved to another instance: records, reads and restores a chat move.
- ``chat_binding``: opens, refuses, clears and rolls back an instance's operator chat binding, and mints an
  operator chat instance.
- ``profile_writes``: writes an instance's model, skills and effort overrides and its chat defaults, and rebinds its
  backing profile.
- ``store``: ``PersonaInstanceStore``, the roster store: one JSON row per instance, minting, events and bindings,
  with each verb family bound on.
- ``lookups``: identity answers that read the roster: a chat's owner persona, an instance's display name and default
  chat, and persona comparison.
- ``identity_lookup``: resolves agent instance ids to their canonical ids through the alias map, as the frame's
  ``identity_map`` says.
- ``independent``: provisions the private persona and profile of an explicitly authored agent, and archives that
  identity when its placement fails.
- ``roster``: the agent roster as Eternia reads it: every offered instance as its wire row, and an instance's
  steering.
- ``detail``: answers ``runtime.persona.instance.detail``: one agent's detail, read when it is opened.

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

from agent_runtime.agents.identity.persona_assignments.identity import canonical_chat_instance_id, canonical_persona_instance_id, chat_session_is_foreign_to_instance, chat_session_owner_instance_id, normalize_persona_id, persona_chat_session_id_for, persona_instance_id_for, persona_instance_id_for_placement, display_name_for_profile, _normalize_instance_source_persona

from agent_runtime.agents.identity.persona_assignments.instance_kind import InstanceKind, is_machine_local_instance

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
    "InstanceKind",
    "PersonaInstanceRetireError",
    "PersonaInstanceScan",
    "PersonaInstanceStore",
    "PersonaScanRefusal",
    "RetiredPersonaInstanceError",
    "StaleModelOverrideWrite",
    "display_name_for_profile",
    "_normalize_instance_source_persona",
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
