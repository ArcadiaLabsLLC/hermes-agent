"""Moves a chat from before the switch onto the session owner: which store holds it, its backup, its parts and what still waited.

The door of the fork feature ``old-chats``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. The chat store itself and whose a
chat is are ``chats``', below. Its modules:

- ``legacy_adoption``: moves an agent's older chat from the chat head's store into its own profile's.
- ``old_chat_parts``: adopts an old chat the old engine compressed whole, under its first part's id.
- ``switch_backup``: the backup of the namespace's chats made once before the first of those moves.
- ``waited_messages``: the messages the old engine's queue still held when the install's chats moved to the session
  owner, answered to their person until shown.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "adopt_chat": "agent_runtime.old_chats.legacy_adoption",
    "adopt_legacy_chats": "agent_runtime.old_chats.legacy_adoption",
    "adopt_legacy_chats_rpc": "agent_runtime.old_chats.legacy_adoption",
    "bind_old_chat_parts": "agent_runtime.old_chats.old_chat_parts",
    "ChatNotAdopted": "agent_runtime.old_chats.switch_backup",
    "follow_old_chat_parts": "agent_runtime.old_chats.old_chat_parts",
    "old_chat_first_part": "agent_runtime.old_chats.old_chat_parts",
    "settle_before_opening": "agent_runtime.old_chats.legacy_adoption",
    "settled_effort": "agent_runtime.old_chats.legacy_adoption",
    "unsettled_config": "agent_runtime.old_chats.legacy_adoption",
    "waited_messages_rpc": "agent_runtime.old_chats.waited_messages",
    "waited_shown_rpc": "agent_runtime.old_chats.waited_messages",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
