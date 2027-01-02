"""Puts a chat on an agent: whose copy and account a chat is, and moving it to another one.

The door of the fork feature ``chat-binding``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Which store holds a chat
and whose it is recorded as are ``chats``', below; agents are ``agents``', below it. Its modules:

- ``acting_account``: holds a connection of this computer's Eternia to the account it says it acts for: what Eternia
  sends, on that account's chats.
- ``authority_chat_owner``: stamps a chat made on the session authority with its agent and account, and answers the
  lists' calls.
- ``chat_bind``: binds an instance to a durable chat (``bind_chat``), opens a titled operator chat, adds a placed
  instance with its chat and persists the chat root they bind.
- ``chat_heads``: resolves each conversation's and each profile's chat head, binds a head on first use and lists the
  heads to read.
- ``chat_list_moves``: announces a listed chat's move (created, archived, renamed, deleted) once on the event log,
  from whichever process made it.
- ``current_chat``: makes the chat a person opens or writes in its agent's current one, moving it onto that copy of
  the agent first when another one, or the agent's bare name, has it.
- ``first_message``: whether what every first message needs is loaded, told to each connection of Eternia.
- ``held_before``: which agents held a chat before it moved, for the names on its older answers.
- ``opened_outside``: whose a chat is that somebody opened by writing to an agent's bot, and whether it is a guest's.
- ``owner_chat_moves``: tells a chat renamed, archived or deleted on the session owner, as the serve's verbs do.
- ``persona_chat_durability``: makes sure a chat root's SessionDB row and ownership exist before its pointer is
  bound, and heals a minted stub prompt.
- ``persona_chat_move``: moves a saved chat to another instance of its agent, the one rebind owner.
- ``whose_chat``: whether a chat is an account's, for every press on it, and which of a profile's chats are, for the
  lists. One named step in an Insights recording.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "FIRST_MESSAGE": "agent_runtime.chat_binding.first_message",
    "loading_begins": "agent_runtime.chat_binding.first_message",
    "loading_is_over": "agent_runtime.chat_binding.first_message",
    "part_of_loading": "agent_runtime.chat_binding.first_message",
    "account_reaches_helper": "agent_runtime.chat_binding.authority_chat_owner",
    "archived_chats_rpc": "agent_runtime.chat_binding.authority_chat_owner",
    "CHAT_MOVED_EVENT": "agent_runtime.chat_binding.persona_chat_move",
    "former_holders": "agent_runtime.chat_binding.held_before",
    "hold_connections_to_their_account": "agent_runtime.chat_binding.acting_account",
    "make_current": "agent_runtime.chat_binding.current_chat",
    "move_chat": "agent_runtime.chat_binding.persona_chat_move",
    "move_chat_rpc": "agent_runtime.chat_binding.current_chat",
    "named_account": "agent_runtime.chat_binding.authority_chat_owner",
    "own_chats_opened_outside": "agent_runtime.chat_binding.opened_outside",
    "readable_chats_rpc": "agent_runtime.chat_binding.authority_chat_owner",
    "readable_profile_chats": "agent_runtime.chat_binding.whose_chat",
    "stamp_chat_owner": "agent_runtime.chat_binding.authority_chat_owner",
    "tell_chat_moves": "agent_runtime.chat_binding.owner_chat_moves",
    "whose_outside": "agent_runtime.chat_binding.opened_outside",
    "with_a_guest": "agent_runtime.chat_binding.opened_outside",
    "acquired_persona_session_db": "agent_runtime.chat_binding.persona_chat_durability",
    "add_instance": "agent_runtime.chat_binding.chat_bind",
    "announce_chat_list_move": "agent_runtime.chat_binding.chat_list_moves",
    "announce_listed_chat": "agent_runtime.chat_binding.chat_list_moves",
    "announce_stored_chat_renamed": "agent_runtime.chat_binding.chat_list_moves",
    "bind_chat": "agent_runtime.chat_binding.chat_bind",
    "chat_head_for": "agent_runtime.chat_binding.chat_heads",
    "chat_heads": "agent_runtime.chat_binding.chat_heads",
    "CHAT_LIST_MOVES": "agent_runtime.chat_binding.chat_list_moves",
    "create_operator_chat": "agent_runtime.chat_binding.chat_bind",
    "default_persona_session_db": "agent_runtime.chat_binding.persona_chat_durability",
    "durable_chat_root": "agent_runtime.chat_binding.chat_bind",
    "ensure_persona_chat_session": "agent_runtime.chat_binding.persona_chat_durability",
    "first_bind_chat_head": "agent_runtime.chat_binding.chat_heads",
    "instance_session_db": "agent_runtime.chat_binding.persona_chat_durability",
    "listed_chat_owner": "agent_runtime.chat_binding.chat_list_moves",
    "persona_chat_durability": "agent_runtime.chat_binding.persona_chat_durability",
    "persona_session_db_for": "agent_runtime.chat_binding.persona_chat_durability",
    "PersonaChatPersistenceError": "agent_runtime.chat_binding.persona_chat_durability",
    "resolve_conversation_chat_scope": "agent_runtime.chat_binding.chat_heads",
    "stored_chat_delete_notice": "agent_runtime.chat_binding.chat_list_moves",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
