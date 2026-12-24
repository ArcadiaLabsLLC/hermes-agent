"""Chats shared into a workspace: a shared chat's turns travel into its workspace's git slot as append-only logs, fold
turn by turn into one shared store per workspace, and an agent recalls across them.

The door of the fork feature ``shared-chats``: upstream code (the ``session_search`` seam), the serve's RPC methods and
every other fork feature import only the names in ``__all__``; the modules here import one another, never this door.
Its modules:

- ``workspace_chat_export.py``: a chat shared into a workspace travels as append-only turn logs in the workspace's chats folder.
- ``workspace_chat_fold.py``: one shared chat store per workspace per namespace, folded turn by turn from every writer's log.
- ``workspace_chat_turn_end.py``: the turn-end hook that exports a shared chat's turn and folds each home from its remote.
- ``let_go.py``: what a workspace sends to a server's realm by itself stops when it leaves that realm.
- ``workspace_chat_recall.py``: recall across the agent's own store and its workspace's shared chat store.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

_LAZY_EXPORTS: dict[str, str] = {
    "ChatHome": "agent_runtime.shared_chats.workspace_chat_export",
    "drop_chats": "agent_runtime.shared_chats.workspace_chat_fold",
    "export_after_owner_turn": "agent_runtime.shared_chats.workspace_chat_turn_end",
    "export_after_turn": "agent_runtime.shared_chats.workspace_chat_turn_end",
    "fold_from_remote": "agent_runtime.shared_chats.workspace_chat_fold",
    "fold_realm_workspaces": "agent_runtime.shared_chats.workspace_chat_fold",
    "fold_realmless_workspaces": "agent_runtime.shared_chats.workspace_chat_fold",
    "fold_shared_chat_folder": "agent_runtime.shared_chats.workspace_chat_fold",
    "REALMLESS_FOLD_TICK_S": "agent_runtime.shared_chats.workspace_chat_fold",
    "left_sessions_of": "agent_runtime.shared_chats.workspace_chat_export",
    "let_go_of_the_realm": "agent_runtime.shared_chats.let_go",
    "realmless_shared_homes": "agent_runtime.shared_chats.workspace_chat_fold",
    "recall_session_search": "agent_runtime.shared_chats.workspace_chat_recall",
    "register_chats_unshared_listener": "agent_runtime.shared_chats.workspace_chat_fold",
    "route_registered_handler": "agent_runtime.shared_chats.workspace_chat_recall",
    "share_workspace_chat": "agent_runtime.shared_chats.workspace_chat_export",
    "shared_sessions_of": "agent_runtime.shared_chats.workspace_chat_export",
    "SHARED_SOURCE": "agent_runtime.shared_chats.workspace_chat_fold",
    "shared_store_reader": "agent_runtime.shared_chats.workspace_chat_fold",
    "UNIQUE_UID_INDEX": "agent_runtime.shared_chats.workspace_chat_fold",
    "workspace_chat_export": "agent_runtime.shared_chats.workspace_chat_export",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
