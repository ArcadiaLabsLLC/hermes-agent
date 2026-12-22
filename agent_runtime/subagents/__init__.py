"""Shows, steers or stops the child runs an agent starts; the native registry remains the execution owner.

The door of the fork feature ``subagents``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. No spawner, scheduler or new
durable store. Its modules:

- ``model``: the subagent inspection protocol native and operator conversations share: capabilities, refusals and
  request validation.
- ``params``: the parameters each ``runtime.operator.conversation.*`` method honors, including the identity params.
- ``references``: signs opaque, weakly held references to a running child so a stale reference cannot act, without
  keeping a second child registry.
- ``native``: the isolated bridge to upstream's child registry: lists a parent's visible children, their roster,
  tail and owner checks.
- ``compute``: forwards child observation and control to the existing compute supervisor without starting a host,
  and answers the compute-host child's ``observe`` frame.
- ``output``: lets through only complete public event lines from a child's bounded live log.
- ``completion``: reads only whether an authorized child missed a steer, from its captured native transcript.
- ``commands``: keeps idempotent receipts for steer and interrupt commands sent to native children so one request never
  runs twice.
- ``history``: answers a subagent history read for native and operator conversations from their persisted
  observations.
- ``history_store``: reads upstream's existing child completion, transcript and saved-tree stores without writing to
  them.
- ``history_projection``: trims and redacts a child's stored results and tree into the bounded public answer.
- ``child_events``: the bounds a child agent's returned summary and refs are cut to.
- ``settings``: reads and writes the ``delegation`` defaults in one profile's ``config.yaml``.
- ``spawning``: pauses or resumes child spawning for the one host process that runs ``delegate_task``, per profile.
- ``skill_lends``: records skills lent to a live child agent, one record per child, and revokes and sweeps them when
  it ends.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it. A name equal to its module's last segment exports the module itself; ``child_references``
# is named apart from its module ``references`` so an import of that module cannot replace it.
_LAZY_EXPORTS: dict[str, str] = {
    "_named_child": "agent_runtime.subagents.native",
    "bounded_refs": "agent_runtime.subagents.child_events",
    "child_record": "agent_runtime.subagents.native",
    "child_references": "agent_runtime.subagents.references:references",
    "child_registered": "agent_runtime.subagents.native",
    "CommandReceipts": "agent_runtime.subagents.commands",
    "control_ack": "agent_runtime.subagents.compute",
    "control_records": "agent_runtime.subagents.commands",
    "DELEGATION_FIELDS": "agent_runtime.subagents.settings",
    "ERROR_CODES": "agent_runtime.subagents.model",
    "handle_observe": "agent_runtime.subagents.compute",
    "HISTORY_OPERATIONS": "agent_runtime.subagents.model",
    "host_ref": "agent_runtime.subagents.spawning",
    "inspect_history": "agent_runtime.subagents.history",
    "inspect_native": "agent_runtime.subagents.native",
    "inspect_records": "agent_runtime.subagents.native",
    "inspect_settings": "agent_runtime.subagents.settings",
    "inspect_spawning": "agent_runtime.subagents.spawning",
    "LIVE_OPERATIONS": "agent_runtime.subagents.model",
    "METHOD_PARAMS": "agent_runtime.subagents.params",
    "OPERATIONS": "agent_runtime.subagents.model",
    "OPERATOR_IDENTITY_PARAMS": "agent_runtime.subagents.params",
    "public_capabilities": "agent_runtime.subagents.model",
    "read_public_tail": "agent_runtime.subagents.output",
    "read_settings": "agent_runtime.subagents.settings",
    "Refusal": "agent_runtime.subagents.model",
    "registry_snapshot": "agent_runtime.subagents.native",
    "SETTINGS_OPERATIONS": "agent_runtime.subagents.model",
    "skill_lends": "agent_runtime.subagents.skill_lends",
    "SKILLS_OPERATIONS": "agent_runtime.subagents.params",
    "spawn_pause_refusal": "agent_runtime.subagents.spawning",
    "spawning": "agent_runtime.subagents.spawning",
    "SPAWNING_OPERATIONS": "agent_runtime.subagents.model",
    "steer_child": "agent_runtime.subagents.native",
    "still_registered": "agent_runtime.subagents.native",
    "SubagentError": "agent_runtime.subagents.model",
    "SUMMARY_LIMIT": "agent_runtime.subagents.child_events",
    "validate_request": "agent_runtime.subagents.model",
    "write_settings": "agent_runtime.subagents.settings",
    "WRITES": "agent_runtime.subagents.model",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
