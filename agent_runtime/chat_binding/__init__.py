"""Puts a chat on an agent: whose copy and account a chat is, and moving it to another one.

The door of the fork feature ``chat-binding``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Which store holds a chat
and whose it is recorded as are ``chats``', below; agents are ``agents``', below it. Its modules:

- ``acting_account``: holds a connection of this computer's Eternia to the account it says it acts for: what Eternia
  sends, on that account's chats.
- ``authority_chat_owner``: stamps a chat made on the session authority with its agent and account, and answers which
  of a profile's chats an account may read.
- ``current_chat``: makes the chat a person opens or writes in its agent's current one, moving it onto that copy of
  the agent first when another one, or the agent's bare name, has it.
- ``owner_chat_moves``: tells a chat renamed, archived or deleted on the session owner, as the serve's verbs do.
- ``persona_chat_move``: moves a saved chat to another instance of its agent, the one rebind owner.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "account_reaches_helper": "agent_runtime.chat_binding.authority_chat_owner",
    "archived_chats_rpc": "agent_runtime.chat_binding.authority_chat_owner",
    "CHAT_MOVED_EVENT": "agent_runtime.chat_binding.persona_chat_move",
    "hold_connections_to_their_account": "agent_runtime.chat_binding.acting_account",
    "make_current": "agent_runtime.chat_binding.current_chat",
    "move_chat": "agent_runtime.chat_binding.persona_chat_move",
    "move_chat_rpc": "agent_runtime.chat_binding.current_chat",
    "named_account": "agent_runtime.chat_binding.authority_chat_owner",
    "readable_chats_rpc": "agent_runtime.chat_binding.authority_chat_owner",
    "readable_profile_chats": "agent_runtime.chat_binding.authority_chat_owner",
    "stamp_chat_owner": "agent_runtime.chat_binding.authority_chat_owner",
    "tell_chat_moves": "agent_runtime.chat_binding.owner_chat_moves",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
