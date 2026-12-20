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
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
