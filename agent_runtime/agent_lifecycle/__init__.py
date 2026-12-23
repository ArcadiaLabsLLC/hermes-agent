"""Changes which agents exist: makes one, gives one a seat, copies, deletes or retires one.

The door of the fork feature ``agent-lifecycle``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door.

``runtime.agent.create`` makes a NEW agent, its own persona and profile, and seats it when a workspace is named;
``runtime.agent.place`` seats an EXISTING agent once more (owner 2026-11-19: "the action should be split"). The CLI's
``persona instance create --independent-agent`` / ``--add-instance`` run the same two functions. Its modules:

- ``perform``: the create sequence, and ``place_agent_seat``, the place as a step of something already decided.
- ``gates``: the refusals answered before any write.
- ``mint``: the new agent, the seated instance with its chat root or the unseated template, and their refusals.
- ``agent_copy_delete``: deletes an agent copy you made, in one step: it leaves every agent list.
- ``agent_retire``: the inverse of the placement verb: one call takes an agent off the level.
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
    "place_agent_seat": "agent_runtime.agent_lifecycle.perform",
    "seed_fresh_install_persona": "agent_runtime.agent_lifecycle.fresh_install_seed",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
