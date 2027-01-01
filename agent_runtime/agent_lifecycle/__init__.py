"""Changes which agents exist: makes one, gives one a seat, copies, deletes or retires one.

The door of the fork feature ``agent-lifecycle``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door.

``runtime.agent.create`` makes a NEW agent, its own persona and profile, and seats it when a workspace is named;
``runtime.agent.place`` seats an EXISTING agent once more (owner 2026-11-19: "the action should be split"). The CLI's
``persona instance create --independent-agent`` / ``--add-instance`` run the same two functions. Its modules:

- ``perform``: the create sequence, and ``place_agent_seat``, the place as a step of something already decided.
- ``gates``: the refusals answered before any write.
- ``mint``: the new agent, the seated instance with its chat root or the unseated template, and their refusals.
- ``phases``: the placement payload, the slot policy and the reply read back from the actor.
- ``seat``: the one write that stands an agent's instance on its workspace's office level.
- ``finish``: the desk and the answer.
- ``agent_create_reservations``: one receipt per retry key, so one press never makes two agents.
- ``agent_create_phases``: sub-phase spans for one create, as a log receipt.
- ``independent``: a new agent's own persona, profile and first instance, one identity per placement or create key.
- ``agent_profile_create``: an agent's own profile home is made by upstream's one profile creator.
- ``agent_duplicate``: duplicates an agent under a new name, in one step, memory included.
- ``profile_promote``: makes an agent out of a raw Hermes profile.
- ``seat_follow``: a seat's office placement and chats name the agent its instance record names.
- ``workspace_move``: an agent goes to another workspace as itself, its chats, model and bot with it.
- ``sort_existing``: stages a shipped agent's profile and places its reference, for a fresh install and for a realm
  pull that meets a seat of one this install never held.
- ``agent_copy_delete``: deletes an agent copy you made, in one step: it leaves every agent list.
- ``agent_retire``: the inverse of the placement verb: one call takes an agent off the level.
- ``staff``: staffs a workspace with N instances of an agent, reusing idle seated instances before placing new ones.
- ``fresh_install_seed``: the agents a root without agents gets: Neko Mission Lead and Base Agent.

What a create is asked and refused in (``outcome``, ``roster``, ``display_name``, ``placement_id``, ``request``) stays
in the feature ``agents``, below this one: the placement check reads it.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "agent_retire": "agent_runtime.agent_lifecycle.agent_retire",
    "AgentRetireOutcome": "agent_runtime.agent_lifecycle.agent_retire",
    "AgentRetireRefusal": "agent_runtime.agent_lifecycle.agent_retire",
    "CONFLICT_REASONS": "agent_runtime.agent_lifecycle.agent_retire",
    "delete_agent_copy": "agent_runtime.agent_lifecycle.agent_copy_delete",
    "fresh_install_seed": "agent_runtime.agent_lifecycle.fresh_install_seed",
    "perform_agent_create": "agent_runtime.agent_lifecycle.perform",
    "perform_agent_place": "agent_runtime.agent_lifecycle.perform",
    "perform_agent_retire": "agent_runtime.agent_lifecycle.agent_retire",
    "only_read_refusal": "agent_runtime.agent_lifecycle.gates",
    "place_agent_seat": "agent_runtime.agent_lifecycle.perform",
    "seed_fresh_install_persona": "agent_runtime.agent_lifecycle.fresh_install_seed",
    "_reply": "agent_runtime.agent_lifecycle.phases",
    "_repoint": "agent_runtime.agent_lifecycle.agent_duplicate",
    "agent_create_phases": "agent_runtime.agent_lifecycle.agent_create_phases",
    "agent_create_reservations": "agent_runtime.agent_lifecycle.agent_create_reservations",
    "agent_duplicate": "agent_runtime.agent_lifecycle.agent_duplicate",
    "AGENT_NAME_LOCK": "agent_runtime.agent_lifecycle.agent_duplicate",
    "AgentDuplicateRefused": "agent_runtime.agent_lifecycle.agent_duplicate",
    "_carried_model_config": "agent_runtime.agent_lifecycle.independent",
    "create_agent_profile": "agent_runtime.agent_lifecycle.agent_profile_create",
    "free_profile_name": "agent_runtime.agent_lifecycle.agent_profile_create",
    "create_independent_agent": "agent_runtime.agent_lifecycle.independent",
    "duplicate_agent": "agent_runtime.agent_lifecycle.agent_duplicate",
    "place": "agent_runtime.agent_lifecycle.finish",
    "place_if_missing": "agent_runtime.agent_lifecycle.sort_existing",
    "placement_slot_for": "agent_runtime.agent_lifecycle.phases",
    "promote_profile_to_persona": "agent_runtime.agent_lifecycle.profile_promote",
    "seat_follow": "agent_runtime.agent_lifecycle.seat_follow",
    "coordinator_scope": "agent_runtime.agent_lifecycle.staff",
    "idle_instances": "agent_runtime.agent_lifecycle.staff",
    "reuse_or_place": "agent_runtime.agent_lifecycle.staff",
    "running_group_chat_seats": "agent_runtime.agent_lifecycle.staff",
    "spawn_refusal": "agent_runtime.agent_lifecycle.staff",
    "staff_agent_instances": "agent_runtime.agent_lifecycle.staff",
    "StaffRefused": "agent_runtime.agent_lifecycle.staff",
    "AgentBusy": "agent_runtime.agent_lifecycle.workspace_move",
    "move_to_workspace": "agent_runtime.agent_lifecycle.workspace_move",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
