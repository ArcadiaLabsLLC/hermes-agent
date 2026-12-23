"""Reads saved chats back: what was said, the agent's answers about its own chats, and who may address one.

The door of the fork feature ``chat-history``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Which store holds a chat
and whose it is are ``chats``', below; undoing a chat is ``chat-undo``, above. Its modules:

- ``harness_query/``: the one read-only core answering roster, instance, sessions and live QA questions for the
  in-turn ``harness_query`` tool and the ``hermes harness query`` verb.
- ``compaction_marks``: says in each row a compression rewrote what a person is shown of it.
- ``conversation_access``: checks a console caller may read a peer chat through the native transcript reader.
- ``media_messages``: reads the saved chats' messages that declare media, newest first, from every chat head.
- ``operator_session_access``: resolves which operator chat a console call addresses and opens the checked read
  and owner-checked write handles on it, refusing with ``OperatorConversationRefused``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "answer": "agent_runtime.chat_history.harness_query.core",
    "chat_media_messages": "agent_runtime.chat_history.media_messages",
    "conversation_access": "agent_runtime.chat_history.conversation_access",
    "exact_operator_target": "agent_runtime.chat_history.operator_session_access",
    "harness_query": "agent_runtime.chat_history.harness_query",
    "inspection_identity": "agent_runtime.chat_history.operator_session_access",
    "mark_compacted_rows": "agent_runtime.chat_history.compaction_marks",
    "operator_session_read": "agent_runtime.chat_history.operator_session_access",
    "operator_session_writer": "agent_runtime.chat_history.operator_session_access",
    "OperatorConversationRefused": "agent_runtime.chat_history.operator_session_access",
    "peer_chat_selection": "agent_runtime.chat_history.conversation_access",
    "QUESTIONS": "agent_runtime.chat_history.harness_query.core",
    "require_peer_chat": "agent_runtime.chat_history.conversation_access",
    "resolve_instance": "agent_runtime.chat_history.harness_query.core",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
