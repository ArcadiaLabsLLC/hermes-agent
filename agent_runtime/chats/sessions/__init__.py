"""The sessions part of the chats feature: which session a chat is, its history, continuity and the conversations on the service.

- ``persona_chat_history/``: the roster of a persona's chats, one chat's transcript, the trace tail.
- ``persona_chat_continuity/``: native persona-chat continuity primitives.
- ``conversations/``: independent native conversations on the authenticated Hermes service.

Outside code imports ``agent_runtime.chats``, never this folder.
"""

__layer__ = "models"
