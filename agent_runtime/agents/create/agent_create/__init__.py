"""The ONE agent-create sequence, and the policy layer above its stores.

Two callers reach the same durable chokepoints — ``PersonaInstanceStore.
add_instance`` and ``OfficeStore.upsert_actor`` — and would silently disagree
about everything that sits ABOVE them:

* the argv lane, ``harness persona instance create --add-instance`` /
  ``--independent-agent`` (``hermes_cli/harness_parts/persona/lifecycle_commands.py``), which
  since RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT maps argv onto the method's params
  and runs :func:`perform_agent_place` / :func:`perform_agent_create` (``open-chat
  --add-instance`` and ``runtime.persona.instance.create``'s placing keys are refused), and
* the method lane, ``runtime.agent.create`` / ``runtime.agent.place`` (``serve_rpc.py``).

Since 2026-11-19 the method lane has two verbs over the ONE sequence (owner:
"the action should be split"): ``runtime.agent.create`` makes a NEW agent —
its own persona and profile — and seats it (:class:`AgentCreate`);
``runtime.agent.place`` seats an EXISTING agent once more, minting no persona
or profile (:class:`AgentPlace`, which overrides only the instance phase). The
argv ``--add-instance`` door is a place, through this sequence.

The store methods are callable and unwelded (verified 2026-08-16), so nothing
had to be extracted out of ``persona_assignments.py``. What DID have to move is
the layer above them, because a handler calling the store directly drops it
without a word — the placement-id validation, the token/text normalisation, and
above all the **honest default display name** rule.

Why the naming rule is the load-bearing one
-------------------------------------------
An omitted name must fall back to the persona's OWN configured
``display_name`` ("QA Agent"), never to the title-cased persona id ("Qa") the
store template mints when it is handed nothing. The launcher's conversational
fold keys on persona+display_name, so a lane that minted "Qa" would fold a new
placement onto a channel it does not belong to. This module is the ONE copy of
that rule; :func:`honest_default_display_name` is what both lanes call.

Where this deviates from the plan, out loud
-------------------------------------------
``archive/2026-08-22-pre-consolidation/AGENT_CREATE_ONE_CALL_PLAN_2026-08-16.md`` AC-0 says the extraction goes
"UPWARD, not downward" — into the CLI's ``persona_commands.py``. That direction
was not available when this landed: the file was ``exec``'d into
``hermes_cli/harness.py``'s globals and its functions closed over names that
lived nowhere else. It is an importable package now
(``hermes_cli/harness_parts/persona/``, lanes H1/H3), but the direction stays
right on its own terms: the shared layer lives where BOTH lanes can import it
without a CLI dependency, which is here, and the CLI calls down into it. The plan's requirement
("the CLI and the RPC handler share one copy", "do not invent a second rule")
is met; only its stated direction is not.

UC-H1: the ORCHESTRATION moved here too
---------------------------------------
AC-1 shared the *policy* (naming, normalisation, payload shape) but left the
sequence — reserve → mint → place → compensate/resume — welded inline into
``serve_rpc._runtime_agent_create``, and therefore welded to JSON-RPC
``rid``/``ok``/``err`` envelopes. That made the atomic create reachable from
exactly one door: a live ``harness serve``. :func:`perform_agent_create` is
that sequence with the envelope peeled off; ``serve_rpc`` is a translation
shim over it, and any future MCP tool wraps it the same way. (``harness agent
create`` called it directly until 2026-10-02, when the argv verb was deleted —
owner ruling, method-only.) One sequence, zero copies.

The refusal codes are still the JSON-RPC vocabulary (:data:`ERR_CONFLICT` and
friends) because the RPC lane is the fielded consumer and its ``data.reason``
strings are decoded by the launcher (``mission_agent_create_rpc.dart``). Other
lanes map that vocabulary to their own; they do not get to re-spell it.

The package map (program rule 16; layout sheet ``agent_create.md`` §1)
----------------------------------------------------------------------

One request's validation, one sequence, the phases the sequence writes, and
the vocabulary both lanes answer in. Modules, lowest layer first (no module
imports one above it — W0-G6):

Models:

- ``outcome``: the create's vocabulary and errors: the refusal codes, phase names, persona reasons, reservation-fault
  stamps, the exceptions and the outcome a create answers with.
- ``attempt``: one create call's working state and the typed results the mint steps hand on.

Stores:

- ``roster``: the persona roster a create may draw from, its accepted spellings and the not-found refusal every
  create door checks before writing.
- ``display_name``: names a new seat when the client sends none: the persona's own display name, numbered across its
  placed instances.
- ``placement_id``: mints a seat's placement id when the client sends none and fences a client-sent one as deliberate.
- ``request``: ``AgentCreateRequest`` and the one validation walk that checks syntax, roster, position and skills in
  that order.
- ``phases``: the placement payload and slot policy, the skills phase (install, verify, resolve, assign), the reply
  read back from the actor, and the compensation that retires a row whose placement failed.
- ``placement_faults``: the table that maps a store exception on placement to the create's compensated refusal.
- ``recovery``: holds one scoped intent and owner per placement so a create interrupted by process death is
  recovered or refused, not seated twice.
- ``seat``: the one seating write that stands a workspace's agent instance on that workspace's office level, and
  seats instances left unseated.

Lanes:

- ``gates``: the refusals answered before any write: caller backstop, request parse and name rule, unknown workspace
  and a reservation that could not open.
- ``mint``: the first durable write: mints the new agent, the seated instance with its chat root or the unseated
  template, with the mint's refusals.
- ``finish``: after the mint: places the seat, shapes the seated reply, runs the skills step, writes ``done`` and
  announces the roster; or answers for an unseated template.
- ``resume``: decides what a reservation receipt already on disk means: replay, resume skills or placement, or refuse
  a rolled-back create.
- ``perform``: ``perform_agent_create`` and ``perform_agent_place``, the one create sequence run as named steps,
  and ``place_agent_seat``, the place sequence as a step of something already decided (no call check).
- ``staff``: staffs a workspace with N instances of an agent, reusing idle seated instances before placing new ones.

Entry points and the modules an agent opens: ``perform_agent_create`` (both
lanes) — perform, gates, mint, finish, resume, request, phases (a table module, ``placement_faults``, is
read like ``outcome`` and not counted); ``normalize_agent_create`` — request, roster,
display_name, placement_id; ``require_known_persona`` / the roster spellings — roster;
``run_skills_phase`` (the resume lane) — phases, request;
``placement_slot_for`` (``rpc_methods/agent.py``) — phases.

Stores written (through their own doors, never here): the persona-instance
roster, the office actor, the agent-create reservation receipt, and the
instance's skill overrides. Siblings ``agent_create_phases`` and
``agent_create_reservations`` stay modules of their own.

Every name an importer or a test takes from ``agent_runtime.agents.create.agent_create`` is
re-exported below, so no importer changes with the package.
"""

from __future__ import annotations

# The names the single file bound by import, kept as package attributes: a
# test reads a refusal's reason constant off ``agent_create`` by name.
from agent_runtime.vocabulary import (
    PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
    looks_like_deliberate_placement,
    placement_id_not_discriminable_message,
)
from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid, AgentCreateOutcome, AgentCreateRefusal, AgentCreateSkillsRefused, DEFAULT_AGENT_FOLDER, ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, MAX_IDEMPOTENCY_KEY_LENGTH, PERSONA_NOT_FOUND_REASON, PERSONA_ROSTER_UNAVAILABLE_REASON, PHASE_INSTANCE, PHASE_PLACEMENT, PHASE_SKILLS, PHASES, PersonaRosterUnavailable, _RESERVATION_ROLLED_BACK, _SKILLS_RETRY_SENTENCE, refused, _skills_refusal, persona_roster_unavailable_message
from agent_runtime.agents.create.agent_create.roster import PERSONA_CHOICE_LIST_LIMIT, _persona_is_unknown, _placeable_persona_choice_text, persona_by_id, persona_not_found_message, persona_roster, require_known_persona, resolve_persona
from agent_runtime.agents.create.agent_create.display_name import honest_default_display_name
from agent_runtime.agents.create.agent_create.placement_id import mint_placement_id
from agent_runtime.agents.create.agent_create.request import AgentCreateRequest, MAX_SKILLS, _position, _skills, normalize_agent_create
from agent_runtime.agents.create.agent_create.phases import _inherited_skills_ack, _live_actor, _observed_skills, _reply, _stamp_fresh_skills, compensate_failed_placement, placement_actor_payload, placement_position_policy, placement_slot_for, SkillsPhase, run_skills_phase
from agent_runtime.agents.create.agent_create.placement_faults import PLACEMENT_FAULTS, refuse_placement
from agent_runtime.agents.create.agent_create.mint import MINT_FAULTS, mint_new_agent
from agent_runtime.agents.create.agent_create.resume import RESUME_ACTIONS
from agent_runtime.agents.create.agent_create.perform import AgentCreate, AgentPlace, perform_agent_create, perform_agent_place, place_agent_seat

__layer__ = "lanes"
