"""Your realms and workspaces as a list you manage: the lists and their rows, create, activate, rename, archive,
move, delete and template a workspace, create, archive and pick the default realm, declare a workspace's slots and
show them with its shared chats.

The door of the fork feature ``workspace-admin``, ordered above ``work`` (it composes the workspace records, boards,
offices, agents, work activity and realm state): upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``default_realm``: the account's default realm: which realm a new workspace lands in, and setting it.
- ``realm_manage``: creating a realm, putting one away and bringing it back.
- ``workspace_rows``: the workspace and realm wire rows, with a realm's sync state and re-key history.
- ``workspace_lists``: the workspace and realm lists as Eternia reads them, with the active and default ids.
- ``scope_activation``: parking the two scope pointers (the active realm and workspace).
- ``workspace_create``: creating a workspace in its realm.
- ``workspace_template``: copying a template's content into a new workspace.
- ``workspace_manage``: renaming, archiving, unarchiving, moving and deleting a workspace that exists.
- ``workspace_slot_declare``: declaring a workspace's slot set, dropping what a repointed slot leaves behind.
- ``workspace_slot_show``: a workspace's slots as this machine fills them, beside its shared chats.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "show": "agent_runtime.workspace_admin.workspace_slot_show",
    "COPY_SCOPES": "agent_runtime.workspace_admin.workspace_template",
    "DefaultRealmRefused": "agent_runtime.workspace_admin.default_realm",
    "RealmManageRefused": "agent_runtime.workspace_admin.realm_manage",
    "TemplateWorkspaceNotFound": "agent_runtime.workspace_admin.workspace_create",
    "WorkspaceCreationReason": "agent_runtime.workspace_admin.workspace_create",
    "WorkspaceCreationRefused": "agent_runtime.workspace_admin.workspace_create",
    "WorkspaceManageRefused": "agent_runtime.workspace_admin.workspace_manage",
    "WorkspaceRealmRefused": "agent_runtime.workspace_admin.workspace_create",
    "activate_realm": "agent_runtime.workspace_admin.scope_activation",
    "activate_workspace": "agent_runtime.workspace_admin.scope_activation",
    "apply_workspace_create": "agent_runtime.workspace_admin.workspace_create",
    "archive_realm": "agent_runtime.workspace_admin.realm_manage",
    "archive_workspace": "agent_runtime.workspace_admin.workspace_manage",
    "assign_workspace_realm": "agent_runtime.workspace_admin.workspace_create",
    "conversations_workspace": "agent_runtime.workspace_admin.workspace_create",
    "create_realm": "agent_runtime.workspace_admin.realm_manage",
    "create_workspace": "agent_runtime.workspace_admin.workspace_create",
    "declare_as_publisher": "agent_runtime.workspace_admin.workspace_slot_declare",
    "default_realm_id": "agent_runtime.workspace_admin.default_realm",
    "default_realm_row": "agent_runtime.workspace_admin.default_realm",
    "delete_workspace": "agent_runtime.workspace_admin.workspace_manage",
    "move_workspace_realm": "agent_runtime.workspace_admin.workspace_manage",
    "plan_workspace_create": "agent_runtime.workspace_admin.workspace_create",
    "read_realm": "agent_runtime.workspace_admin.workspace_lists",
    "read_realm_list": "agent_runtime.workspace_admin.workspace_lists",
    "read_workspace": "agent_runtime.workspace_admin.workspace_lists",
    "read_workspace_list": "agent_runtime.workspace_admin.workspace_lists",
    "realm_exists": "agent_runtime.workspace_admin.workspace_lists",
    "realm_row": "agent_runtime.workspace_admin.scope_activation",
    "reconcile_active_workspace_to_realm": "agent_runtime.workspace_admin.scope_activation",
    "remove_workspace": "agent_runtime.workspace_admin.workspace_manage",
    "rename_workspace": "agent_runtime.workspace_admin.workspace_manage",
    "unarchive_realm": "agent_runtime.workspace_admin.realm_manage",
    "unarchive_workspace": "agent_runtime.workspace_admin.workspace_manage",
    "workspace_row": "agent_runtime.workspace_admin.scope_activation",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
