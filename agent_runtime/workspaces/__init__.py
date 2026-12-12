"""Creates and manages workspaces: their realm, categories and guidance, the repositories each one binds (slots) and how this machine fills them, and project folders.

The door of the fork feature ``workspaces``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``manage/``: making and managing workspaces: creating, unarchiving and moving them, the scope a lane works in, their
  categories and guidance, the template copy, parking the scope pointers, and the workspace and realm rows and lists.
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
    "activate_realm": "agent_runtime.workspaces.manage.scope_activation",
    "activate_workspace": "agent_runtime.workspaces.manage.scope_activation",
    "addressable_roster": "agent_runtime.workspaces.manage.workspace_scope",
    "agent_tree": "agent_runtime.workspaces.project_files.agent_tree",
    "AgentNotFound": "agent_runtime.workspaces.project_files.agent_tree",
    "apply_workspace_create": "agent_runtime.workspaces.manage.workspace_create",
    "archive_workspace": "agent_runtime.workspaces.manage.workspace_manage",
    "artifacts_list": "agent_runtime.workspaces.manage.workspace_categories",
    "assign_workspace_realm": "agent_runtime.workspaces.manage.workspace_create",
    "CATEGORIES": "agent_runtime.workspaces.manage.workspace_categories",
    "category": "agent_runtime.workspaces.manage.workspace_categories",
    "category_context": "agent_runtime.workspaces.manage.workspace_categories",
    "changes": "agent_runtime.workspaces.project_files.changes",
    "check_pattern": "agent_runtime.workspaces.project_files.patterns",
    "checked_text": "agent_runtime.workspaces.project_files.writer",
    "conversations_workspace": "agent_runtime.workspaces.manage.workspace_create",
    "COPY_SCOPES": "agent_runtime.workspaces.manage.workspace_template",
    "copy_workspace_content": "agent_runtime.workspaces.manage.workspace_template",
    "create_workspace": "agent_runtime.workspaces.manage.workspace_create",
    "Deadline": "agent_runtime.workspaces.project_files.patterns",
    "default_board_slot": "agent_runtime.workspaces.manage.workspace_categories",
    "DEFAULT_DEPTH": "agent_runtime.workspaces.project_files.rules",
    "delete_workspace": "agent_runtime.workspaces.manage.workspace_manage",
    "diff": "agent_runtime.workspaces.project_files.changes",
    "DOCUMENTS": "agent_runtime.workspaces.manage.workspace_categories",
    "effective_workspace_id": "agent_runtime.workspaces.manage.workspace_scope",
    "enforce_share_rule": "agent_runtime.workspaces.manage.workspace_categories",
    "exact_scoped_instance_ids": "agent_runtime.workspaces.manage.workspace_scope",
    "fallback_match": "agent_runtime.workspaces.project_files.fallback_match",
    "grep_lines": "agent_runtime.workspaces.project_files.replies",
    "grep_matches": "agent_runtime.workspaces.project_files.reader",
    "GUIDANCE": "agent_runtime.workspaces.manage.workspace_categories",
    "GUIDANCE_MAX_CHARS": "agent_runtime.workspaces.manage.workspace_categories",
    "lane_workspace": "agent_runtime.workspaces.manage.workspace_scope",
    "LaneWorkspace": "agent_runtime.workspaces.manage.workspace_scope",
    "LinePattern": "agent_runtime.workspaces.project_files.patterns",
    "MAX_WILDCARDS": "agent_runtime.workspaces.project_files.rules",
    "move_workspace_realm": "agent_runtime.workspaces.manage.workspace_manage",
    "NameGlob": "agent_runtime.workspaces.project_files.patterns",
    "native_match": "agent_runtime.workspaces.project_files.native_match",
    "NativeMatchError": "agent_runtime.workspaces.project_files.native_match",
    "normalize_copy_scopes": "agent_runtime.workspaces.manage.workspace_template",
    "patch": "agent_runtime.workspaces.project_files.writer",
    "patterns": "agent_runtime.workspaces.project_files.patterns",
    "perform_scope_activation": "agent_runtime.workspaces.manage.scope_activation",
    "plan_workspace_create": "agent_runtime.workspaces.manage.workspace_create",
    "ProjectFileRefusal": "agent_runtime.workspaces.project_files.rules",
    "read": "agent_runtime.workspaces.project_files.reader",
    "read_realm": "agent_runtime.workspaces.manage.workspace_lists",
    "read_realm_list": "agent_runtime.workspaces.manage.workspace_lists",
    "read_workspace": "agent_runtime.workspaces.manage.workspace_lists",
    "read_workspace_list": "agent_runtime.workspaces.manage.workspace_lists",
    "reader": "agent_runtime.workspaces.project_files.reader",
    "realm_exists": "agent_runtime.workspaces.manage.workspace_lists",
    "realm_list": "agent_runtime.workspaces.manage.workspace_lists",
    "realm_row": "agent_runtime.workspaces.manage.scope_activation",
    "realm_summary": "agent_runtime.workspaces.manage.workspace_rows",
    "REALM_USE_METHOD": "agent_runtime.workspaces.manage.scope_activation",
    "reconcile_active_workspace_to_realm": "agent_runtime.workspaces.manage.scope_activation",
    "RECONCILE_KEPT": "agent_runtime.workspaces.manage.scope_activation",
    "REFUSAL_CODES": "agent_runtime.workspaces.project_files.rules",
    "remove_workspace": "agent_runtime.workspaces.manage.workspace_manage",
    "rename_workspace": "agent_runtime.workspaces.manage.workspace_manage",
    "rules": "agent_runtime.workspaces.project_files.rules",
    "SearchCancelled": "agent_runtime.workspaces.project_files.native_match",
    "set_category": "agent_runtime.workspaces.manage.workspace_categories",
    "set_guidance": "agent_runtime.workspaces.manage.workspace_categories",
    "source_controlled": "agent_runtime.workspaces.manage.workspace_categories",
    "status": "agent_runtime.workspaces.project_files.changes",
    "TemplateWorkspaceNotFound": "agent_runtime.workspaces.manage.workspace_create",
    "tree_entries": "agent_runtime.workspaces.project_files.reader",
    "unarchive_workspace": "agent_runtime.workspaces.manage.workspace_manage",
    "workspace_create": "agent_runtime.workspaces.manage.workspace_create",
    "workspace_list": "agent_runtime.workspaces.manage.workspace_lists",
    "workspace_manage": "agent_runtime.workspaces.manage.workspace_manage",
    "workspace_row": "agent_runtime.workspaces.manage.scope_activation",
    "workspace_rows": "agent_runtime.workspaces.manage.workspace_rows",
    "workspace_scope": "agent_runtime.workspaces.manage.workspace_scope",
    "workspace_summary": "agent_runtime.workspaces.manage.workspace_rows",
    "WORKSPACE_USE_METHOD": "agent_runtime.workspaces.manage.scope_activation",
    "WorkspaceCreationReason": "agent_runtime.workspaces.manage.workspace_create",
    "WorkspaceCreationRefused": "agent_runtime.workspaces.manage.workspace_create",
    "WorkspaceManageRefused": "agent_runtime.workspaces.manage.workspace_manage",
    "WorkspaceRealmRefused": "agent_runtime.workspaces.manage.workspace_create",
    "write": "agent_runtime.workspaces.project_files.writer",
    "WriteDenied": "agent_runtime.workspaces.project_files.writer",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
