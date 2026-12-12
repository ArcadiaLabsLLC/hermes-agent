"""Creates and manages workspaces: their realm, categories and guidance, the repositories each one binds (slots) and how this machine fills them, and project folders.

The door of the fork feature ``workspaces``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``project_files/``: hermes' direct reader of a project folder: the rule spec's values and refusals, the path grammar,
  the walk's skip rules, the glob and line dialects, the reader and writer, git status and diff, an agent's roots as
  one tree, and the native (ripgrep's matcher over ``crates/project_files_match``) and fallback regex engines.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_admissible": "agent_runtime.workspaces.project_files.agent_tree",
    "agent_tree": "agent_runtime.workspaces.project_files.agent_tree",
    "AgentNotFound": "agent_runtime.workspaces.project_files.agent_tree",
    "changes": "agent_runtime.workspaces.project_files.changes",
    "check_pattern": "agent_runtime.workspaces.project_files.patterns",
    "checked_text": "agent_runtime.workspaces.project_files.writer",
    "Deadline": "agent_runtime.workspaces.project_files.patterns",
    "DEFAULT_DEPTH": "agent_runtime.workspaces.project_files.rules",
    "diff": "agent_runtime.workspaces.project_files.changes",
    "fallback_match": "agent_runtime.workspaces.project_files.fallback_match",
    "grep_lines": "agent_runtime.workspaces.project_files.replies",
    "grep_matches": "agent_runtime.workspaces.project_files.reader",
    "LinePattern": "agent_runtime.workspaces.project_files.patterns",
    "MAX_WILDCARDS": "agent_runtime.workspaces.project_files.rules",
    "NameGlob": "agent_runtime.workspaces.project_files.patterns",
    "native_match": "agent_runtime.workspaces.project_files.native_match",
    "NativeMatchError": "agent_runtime.workspaces.project_files.native_match",
    "patch": "agent_runtime.workspaces.project_files.writer",
    "patterns": "agent_runtime.workspaces.project_files.patterns",
    "ProjectFileRefusal": "agent_runtime.workspaces.project_files.rules",
    "read": "agent_runtime.workspaces.project_files.reader",
    "reader": "agent_runtime.workspaces.project_files.reader",
    "REFUSAL_CODES": "agent_runtime.workspaces.project_files.rules",
    "rules": "agent_runtime.workspaces.project_files.rules",
    "SearchCancelled": "agent_runtime.workspaces.project_files.native_match",
    "status": "agent_runtime.workspaces.project_files.changes",
    "tree_entries": "agent_runtime.workspaces.project_files.reader",
    "write": "agent_runtime.workspaces.project_files.writer",
    "WriteDenied": "agent_runtime.workspaces.project_files.writer",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
