"""Builds an agent's rows as Eternia reads them: the directory, one agent's detail, whether it works, a target's proven row, its files.

The door of the fork feature ``agent-views``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. It only reads: who an
agent is and what may be done with it come through the door of ``agents``. Its modules:

- ``instance_catalog``: the client-neutral projection of the persona-instance directory.
- ``instance_working``: whether each agent is working, as Hermes judges it, read for one agent by its id.
- ``target_replies``: answers an exact target request, one proven list row for each target.
- ``detail``: answers ``runtime.persona.instance.detail``: one agent's detail, read when it is opened.
- ``agent_tree``: an agent's files as one confined tree: its assigned slots bound here as roots, with ``tree``,
  ``read`` and ``grep`` over them for remote readers (``runtime.agent.files.*``), on the project-files reader.
- ``agent_file_handles``: which files an agent wrote this engine names to a device driving it: diffs and context
  files, admitted through the agent's tree and its profile home.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it. A name equal to its module's last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_admissible": "agent_runtime.agent_views.agent_tree",
    "agent_file_handles": "agent_runtime.agent_views.agent_file_handles",
    "agent_tree": "agent_runtime.agent_views.agent_tree",
    "agent_written_files": "agent_runtime.agent_views.agent_file_handles",
    "instance_change": "agent_runtime.agent_views.instance_working",
    "persona_instance_detail_for_id": "agent_runtime.agent_views.detail",
    "prepare_instance_catalog": "agent_runtime.agent_views.instance_catalog",
    "resolve_agent_targets": "agent_runtime.agent_views.target_replies",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
