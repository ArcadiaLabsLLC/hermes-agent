"""Creates, copies, places and retires your agents, and keeps who each agent is: its template, its instances, its profile, its look and the agents it starts.

The door of the fork feature ``agents``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``subagents/``: the child agents a running agent starts and the skills lent to them: the wire model, the native
  registry boundary, host observation, operator resolution, the bounded transcript projection, the shared history
  read service and the profile's delegation defaults.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "child_events": "agent_runtime.agents.subagents.child_events",
    "child_record": "agent_runtime.agents.subagents.native",
    "child_registered": "agent_runtime.agents.subagents.native",
    "child_target": "agent_runtime.agents.subagents.skill_lends",
    "CommandReceipts": "agent_runtime.agents.subagents.commands",
    "commands": "agent_runtime.agents.subagents.commands",
    "control_ack": "agent_runtime.agents.subagents.compute",
    "DELEGATION_FIELDS": "agent_runtime.agents.subagents.settings",
    "emit_child_returned": "agent_runtime.agents.subagents.child_events",
    "ERROR_CODES": "agent_runtime.agents.subagents.model",
    "host_ref": "agent_runtime.agents.subagents.spawning",
    "inspect_history": "agent_runtime.agents.subagents.history",
    "inspect_native": "agent_runtime.agents.subagents.native",
    "inspect_operator": "agent_runtime.agents.subagents.operator",
    "inspect_operator_child_skills": "agent_runtime.agents.subagents.operator",
    "inspect_spawning": "agent_runtime.agents.subagents.spawning",
    "lent_to": "agent_runtime.agents.subagents.skill_lends",
    "LIVE_OPERATIONS": "agent_runtime.agents.subagents.model",
    "METHOD_PARAMS": "agent_runtime.agents.subagents.params",
    "native": "agent_runtime.agents.subagents.native",
    "OPERATIONS": "agent_runtime.agents.subagents.model",
    "OPERATOR_IDENTITY_PARAMS": "agent_runtime.agents.subagents.params",
    "read_public_tail": "agent_runtime.agents.subagents.output",
    "read_settings": "agent_runtime.agents.subagents.settings",
    "Refusal": "agent_runtime.agents.subagents.model",
    "skill_lends": "agent_runtime.agents.subagents.skill_lends",
    "SKILLS_OPERATIONS": "agent_runtime.agents.subagents.params",
    "spawn_pause_refusal": "agent_runtime.agents.subagents.spawning",
    "spawning": "agent_runtime.agents.subagents.spawning",
    "SubagentError": "agent_runtime.agents.subagents.model",
    "sweep": "agent_runtime.agents.subagents.skill_lends",
    "write_settings": "agent_runtime.agents.subagents.settings",
    "WRITES": "agent_runtime.agents.subagents.model",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
