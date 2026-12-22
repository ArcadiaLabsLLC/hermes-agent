"""The ONE sequence that makes an agent or gives one a seat.

``runtime.agent.create`` makes a NEW agent, its own persona and profile, and seats it when a workspace is named;
``runtime.agent.place`` seats an EXISTING agent once more (owner 2026-11-19: "the action should be split"). The
CLI's ``persona instance create --independent-agent`` / ``--add-instance`` run the same two functions.

Modules, lowest layer first:

- ``outcome``: the refusal codes, phase names, reasons, exceptions and the outcome a create answers with.
- ``roster``: the persona roster a create may draw from and the not-found refusal.
- ``display_name``: names a new seat when the client sends none, numbered across its agent's placed instances.
- ``placement_id``: mints a seat's placement id when the client sends none and fences a client-sent one.
- ``request``: ``AgentCreateRequest`` and the one validation walk.
- ``phases``: the placement payload, the slot policy and the reply read back from the actor.
- ``seat``: the one write that stands an agent's instance on its workspace's office level.
- ``gates``: the refusals answered before any write.
- ``mint``: the new agent, the seated instance with its chat root or the unseated template, and their refusals.
- ``finish``: the desk and the answer.
- ``perform``: the sequence, and ``place_agent_seat``, the place as a step of something already decided.

The receipt that makes one press one agent is the sibling ``agent_create_reservations``.
"""

from __future__ import annotations

# The names the single file bound by import, kept as package attributes: a
# test reads a refusal's reason constant off ``agent_create`` by name.
from agent_runtime.vocabulary import (
    PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
    looks_like_deliberate_placement,
    placement_id_not_discriminable_message,
)
from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid, AgentCreateOutcome, AgentCreateRefusal, DEFAULT_AGENT_FOLDER, ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, MAX_IDEMPOTENCY_KEY_LENGTH, PERSONA_NOT_FOUND_REASON, PERSONA_ROSTER_UNAVAILABLE_REASON, PHASE_INSTANCE, PHASE_PLACEMENT, PersonaRosterUnavailable, _RESERVATION_ROLLED_BACK, refused, persona_roster_unavailable_message
from agent_runtime.agents.create.agent_create.roster import PERSONA_CHOICE_LIST_LIMIT, _persona_is_unknown, _placeable_persona_choice_text, persona_by_id, persona_not_found_message, persona_roster, require_known_persona, resolve_persona
from agent_runtime.agents.create.agent_create.display_name import honest_default_display_name
from agent_runtime.agents.create.agent_create.placement_id import mint_placement_id
from agent_runtime.agents.create.agent_create.request import AgentCreateRequest, _position, normalize_agent_create
from agent_runtime.agents.create.agent_create.phases import _live_actor, _reply, placement_actor_payload, placement_position_policy, placement_slot_for
from agent_runtime.agents.create.agent_create.mint import MINT_FAULTS, mint_new_agent
from agent_runtime.agents.create.agent_create.perform import AgentCreate, AgentPlace, perform_agent_create, perform_agent_place, place_agent_seat

__layer__ = "lanes"
