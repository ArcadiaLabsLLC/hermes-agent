"""The live-log part of the chats feature: a live, greppable mirror of each chat, and the verbs Eternia runs on a chat open.

- ``chat_live_log/``: live, greppable mirror of a persona-chat transcript: one append-only JSONL file per chat session, regenerable from SessionDB.
- ``chat_verbs/``: the chat verbs Eternia drives on every chat open and first send (history, delete, archive, rename, instance create, turn resolve, queue skill, turn audit), one implementation for the argv and the method door.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
