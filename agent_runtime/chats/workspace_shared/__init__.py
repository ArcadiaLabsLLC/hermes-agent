"""The workspace-shared part of the chats feature: shares a chat into its workspace and recalls across the workspace's shared chats.

- ``workspace_chat_export.py``: a chat shared into a workspace travels as append-only turn logs in the workspace's chats folder.
- ``workspace_chat_fold.py``: one shared chat store per workspace per namespace, folded turn by turn from every writer's log.
- ``workspace_chat_turn_end.py``: the turn-end hook that exports a shared chat's turn and folds each home from its remote.
- ``workspace_chat_recall.py``: recall across the agent's own store and its workspace's shared chat store.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
