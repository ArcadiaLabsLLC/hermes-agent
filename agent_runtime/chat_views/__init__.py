"""What the operator sees of a chat: the console's channel rows, one conversation, session inspection, the mission
list, a history page and the turn audit.

The door of the fork feature ``chat-views``: the serve's RPC methods, the harness CLI and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``summary.py``: ``operator_channel_summary`` and the per-channel builder: the Agent Console's single render
  contract.
- ``listing.py``: lists the operator channels as Eternia reads them: one titles-only row per agent's channel.
- ``conversation.py``: builds one channel's conversation: settles terminal tool calls, orders, dedupes and caps the
  messages.
- ``history_messages.py``: turns one curated history row into a conversation message.
- ``trace_messages.py``: turns one trace entry into conversation messages (progress, thinking, subagent prompts,
  tool calls).
- ``turn_interleave.py``: seats a turn's tool calls between the things it said, in the order its recorded elements
  ran.
- ``operator_conversation.py``: validates the exact operator chat a console call addresses and reads its
  conversation and status from the existing stores.
- ``operator_session_inspection.py``: reads what a console session runs with: its settings, permissions, skills and
  memory.
- ``mission_list.py``: one live projection for the mission deck, attention list, exact navigation and list notices.
- ``history.py``: answers one chat's transcript page, its history search, its pending send queue and one tool call's
  input and output.
- ``audit.py``: reads what a persona's or chat's turns did from the turn journal: tool calls, files written,
  worktrees, branches, commits, model and tokens, newest first.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "audit_namespace": "agent_runtime.chat_views.audit",
    "inspect_operator_memory": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_permissions": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_settings": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_skills": "agent_runtime.chat_views.operator_session_inspection",
    "inspection_persona": "agent_runtime.chat_views.operator_session_inspection",
    "list_missions": "agent_runtime.chat_views.mission_list",
    "mission_changes": "agent_runtime.chat_views.mission_list",
    "MISSION_PARAMS": "agent_runtime.chat_views.mission_list",
    "operator_channel_rows": "agent_runtime.chat_views.listing",
    "operator_channel_summary": "agent_runtime.chat_views.summary",
    "operator_conversation": "agent_runtime.chat_views.operator_conversation",
    "operator_conversation_status": "agent_runtime.chat_views.operator_conversation",
    "operator_session_read": "agent_runtime.chat_views.operator_session_inspection",
    "persona_chat_history_page": "agent_runtime.chat_views.history",
    "persona_chat_history_search": "agent_runtime.chat_views.history",
    "persona_chat_send_queue": "agent_runtime.chat_views.history",
    "persona_chat_tool_io": "agent_runtime.chat_views.history",
    "price_turn_usage": "agent_runtime.chat_views.audit",
    "as_read_by": "agent_runtime.chat_views.listing",
    "read_operator_channel": "agent_runtime.chat_views.listing",
    "read_operator_channel_list": "agent_runtime.chat_views.listing",
    "read_operator_conversation": "agent_runtime.chat_views.operator_conversation",
    "turn_audit": "agent_runtime.chat_views.audit",
    "validate_operator_conversation": "agent_runtime.chat_views.operator_conversation",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
