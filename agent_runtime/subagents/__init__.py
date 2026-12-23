"""The defaults an agent starts its child runs with, and the reach of Steer and Stop; upstream runs and shows the runs.

The door of the fork feature ``subagents``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. No spawner, scheduler or new
durable store. Its modules:

- ``model``: the delegation defaults' methods: parameters, refusals and the request check.
- ``params``: the parameters each ``runtime.operator.conversation.*`` method honors, including the identity params.
- ``references``: signs whose defaults an answer was, so a write from another owner's answer is refused.
- ``compute``: answers the compute-host child's ``observe`` frame.
- ``child_events``: the bounds a child agent's returned summary and refs are cut to.
- ``reach``: Steer and Stop find every child run the chat's list shows.
- ``settings``: reads and writes the ``delegation`` defaults in one profile's ``config.yaml``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it. A name equal to its module's last segment exports the module itself; ``child_references``
# is named apart from its module ``references`` so an import of that module cannot replace it.
_LAZY_EXPORTS: dict[str, str] = {
    "bounded_refs": "agent_runtime.subagents.child_events",
    "child_references": "agent_runtime.subagents.references:references",
    "DELEGATION_FIELDS": "agent_runtime.subagents.settings",
    "handle_observe": "agent_runtime.subagents.compute",
    "inspect_settings": "agent_runtime.subagents.settings",
    "METHOD_PARAMS": "agent_runtime.subagents.params",
    "OPERATIONS": "agent_runtime.subagents.model",
    "OPERATOR_IDENTITY_PARAMS": "agent_runtime.subagents.params",
    "reach_every_listed_helper": "agent_runtime.subagents.reach",
    "read_settings": "agent_runtime.subagents.settings",
    "Refusal": "agent_runtime.subagents.model",
    "SKILLS_OPERATIONS": "agent_runtime.subagents.params",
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
