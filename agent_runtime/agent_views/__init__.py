"""Builds an agent's rows as Eternia reads them: the directory, one agent's detail, the agent and template lists, a target's proven row, its files.

The door of the fork feature ``agent-views``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. It only reads: who an
agent is and what may be done with it come through the door of ``agents``. Its modules:

- ``asked_once``: the original's own answers about folders and the running gateway, each worked out once per question.
- ``instance_catalog``: the client-neutral projection of the persona-instance directory.
- ``roster``: the agent roster as Eternia reads it: every offered instance as its wire row, and an instance's
  steering.
- ``summary``: the wire rows of one agent, lean and full, and the tool-visibility detail left out of the full one.
- ``template_listing``: works out each persona's readiness (missing skills, MCP servers) and answers the template
  lists ``runtime.persona.list`` and ``.get`` return.
- ``template_rows``: the persona wire rows: one row per persona, one per profile template it can place, and the label
  sanitizers they pass through.
- ``agent_settings_summary``: an agent's safe settings: the short, fixed list of fields a device driving this engine
  may read.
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
    "ask_once_per_question": "agent_runtime.agent_views.asked_once",
    "_agent_summary": "agent_runtime.agent_views.template_rows",
    "active_persona_instance_agent_summaries": "agent_runtime.agent_views.summary",
    "offered_persona_instances": "agent_runtime.agent_views.roster",
    "persona_instance_summary": "agent_runtime.agent_views.summary",
    "persona_instance_tool_detail": "agent_runtime.agent_views.summary",
    "read_persona_instance_list": "agent_runtime.agent_views.roster",
    "read_persona_instance_steering": "agent_runtime.agent_views.roster",
    "read_persona_list_with_new_profiles": "agent_runtime.agent_views.template_listing",
    "read_persona_template": "agent_runtime.agent_views.template_listing",
    "SAFE_SETTINGS_FIELDS": "agent_runtime.agent_views.agent_settings_summary",
    "_admissible": "agent_runtime.agent_views.agent_tree",
    "agent_file_handles": "agent_runtime.agent_views.agent_file_handles",
    "agent_tree": "agent_runtime.agent_views.agent_tree",
    "agent_written_files": "agent_runtime.agent_views.agent_file_handles",
    "instance_change": "agent_runtime.agent_views.instance_working",
    "ChatUnavailable": "agent_runtime.agent_views.detail",
    "persona_instance_detail_for_id": "agent_runtime.agent_views.detail",
    "prepare_instance_catalog": "agent_runtime.agent_views.instance_catalog",
    "resolve_agent_targets": "agent_runtime.agent_views.target_replies",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
