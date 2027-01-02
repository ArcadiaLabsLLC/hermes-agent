"""Reads saved chats back: what was said, an agent's answers about its own chats, who may address one, and the missions.

The door of the fork feature ``chat-history``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Which store holds a chat
and whose it is are ``chats``', below; undoing a chat is ``chat-undo``, above. Its modules:

- ``agent_chat_list``: lists an agent's chats for the agent tools and a paired install's roster.
- ``agent_reach``: says whether a paired account reaches an agent's chat that records no account, and who may set how
  much an agent of a shared realm may do in a chat.
- ``agent_recall``: says which saved chats an agent's own tools may read in the turn it runs.
- ``automatic_recall``: finds the lines of saved chats that share telling words with a message, for a turn that is
  reminded without tools.
- ``chat_list``: one chat's lean list row.
- ``everyday_words``: which words of a message tell what it is about.
- ``harness_query/``: the one read-only core answering roster, instance, sessions and live QA questions for the
  in-turn ``harness_query`` tool and the ``hermes harness query`` verb.
- ``chat_pages``: reads a saved chat's rows by the page, for a window that opens a long one by its end.
- ``compaction_marks``: says in each row a compression rewrote what a person is shown of it.
- ``conversation_access``: checks a console caller may read a peer chat through the native transcript reader.
- ``history_rows``: reads the roster's SessionDB rows: the chat session list, one session's row and the fields it
  shows.
- ``chats_on_screen``: leaves out of what Eternia tells an agent of the chats on screen those its chat may not read.
- ``instance_history``: answers account-scoped pages of an instance's past conversations from native history.
- ``live_chats``: which chats are live: a turn running, or a question waiting.
- ``media_messages``: reads the saved chats' messages that declare media, newest first, from every chat head.
- ``messages``: opens one saved chat for a caller, after checking the caller owns it.
- ``mission_goals``: reads the root goals from the same chat heads as saved chats and checks a requested goal is
  visible.
- ``method_params``: the names and parameter keys of the chat lists' calls, for the serve's greeting.
- ``mission_list``: the account's missions as Eternia lists them, the most urgent first.
- ``operator_envelopes``: strips the composed runtime and skill envelopes from operator text for display, keeping
  its media markers.
- ``operator_session_access``: resolves which operator chat a console call addresses and opens the checked read
  and owner-checked write handles on it, refusing with ``OperatorConversationRefused``.
- ``read_words``: the words of a read: a row's persona and message ids, why there is no transcript, the page size.
- ``text``: curates one message's text for display: strips scaffolding, summarizes decisions, masks secrets and
  makes the preview.
- ``thread_reader``: reads what was said in a chat as text, a page or the messages that hold some words, for the
  agents that read a thread and a chat row's last line.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "AgentReach": "agent_runtime.chat_history.agent_reach",
    "StandingReach": "agent_runtime.chat_history.agent_reach",
    "chat_level_refusal": "agent_runtime.chat_history.agent_reach",
    "answer": "agent_runtime.chat_history.harness_query.core",
    "chat_media_messages": "agent_runtime.chat_history.media_messages",
    "exact_operator_agent": "agent_runtime.chat_history.operator_session_access",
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
    "read_chat_page": "agent_runtime.chat_history.chat_pages",
    "resolve_instance": "agent_runtime.chat_history.harness_query.core",
    "agent_recall_store": "agent_runtime.chat_history.agent_recall",
    "ArtifactReader": "agent_runtime.chat_history.messages",
    "canonical_chat_persona_id": "agent_runtime.chat_history.read_words",
    "chat_history_row": "agent_runtime.chat_history.history_rows",
    "chat_in_lane": "agent_runtime.chat_history.agent_recall",
    "session_usage": "agent_runtime.chat_history.history_rows",
    "chat_owner_refusal": "agent_runtime.chat_history.messages",
    "chats_with": "agent_runtime.chat_history.instance_history",
    "ChatSessionReadRefused": "agent_runtime.chat_history.messages",
    "CONVERSATION_LIST_METHOD": "agent_runtime.chat_history.method_params",
    "CONVERSATION_LIST_METHOD_PARAMS": "agent_runtime.chat_history.method_params",
    "episode_chat_matches": "agent_runtime.chat_history.messages",
    "existing_chat": "agent_runtime.chat_history.messages",
    "existing_chat_session": "agent_runtime.chat_history.messages",
    "history_rows": "agent_runtime.chat_history.history_rows",
    "InstanceHistoryRefused": "agent_runtime.chat_history.instance_history",
    "INTERNAL_SCAFFOLDING_MARKERS": "agent_runtime.chat_history.text",
    "list_instance_conversations": "agent_runtime.chat_history.instance_history",
    "logical_persona_chat_client_message_id": "agent_runtime.chat_history.read_words",
    "chats_on_screen_told": "agent_runtime.chat_history.chats_on_screen",
    "newest_chat": "agent_runtime.chat_history.instance_history",
    "read_persona_chat": "agent_runtime.chat_history.instance_history",
    "read_thread": "agent_runtime.chat_history.thread_reader",
    "recalled_lines": "agent_runtime.chat_history.automatic_recall",
    "recall_reader": "agent_runtime.chat_history.agent_recall",
    "recall_scope": "agent_runtime.chat_history.agent_recall",
    "safe_display_body_text": "agent_runtime.chat_history.text",
    "saved_chat_rows": "agent_runtime.chat_history.agent_chat_list",
    "share_owned_chat": "agent_runtime.chat_history.messages",
    "token_usage_fields": "agent_runtime.chat_history.history_rows",
    "validate_operator_conversation": "agent_runtime.chat_history.operator_session_access",
    "verified_turn_account": "agent_runtime.chat_history.messages",
    "installation": "agent_runtime.chat_history.mission_goals",
    "mission_as_read_by": "agent_runtime.chat_history.mission_goals",
    "list_missions": "agent_runtime.chat_history.mission_list",
    "MISSION_PARAMS": "agent_runtime.chat_history.method_params",
    "MissionRefused": "agent_runtime.chat_history.mission_goals",
    "require_mission_goal": "agent_runtime.chat_history.mission_goals",
    "visible_goal_ids": "agent_runtime.chat_history.mission_goals",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
