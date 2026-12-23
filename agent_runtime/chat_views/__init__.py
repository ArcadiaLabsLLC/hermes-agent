"""What the operator sees of a chat: session inspection and the mission list.

The door of the fork feature ``chat-views``: the serve's RPC methods, the harness CLI and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``operator_conversation.py``: validates the exact operator chat a console call addresses.
- ``operator_session_inspection.py``: reads what a console session runs with: its settings, permissions, skills and
  memory.
- ``mission_list.py``: one live projection for the mission deck, attention list, exact navigation and list notices.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "inspect_operator_memory": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_permissions": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_settings": "agent_runtime.chat_views.operator_session_inspection",
    "inspect_operator_skills": "agent_runtime.chat_views.operator_session_inspection",
    "inspection_persona": "agent_runtime.chat_views.operator_session_inspection",
    "list_missions": "agent_runtime.chat_views.mission_list",
    "mission_changes": "agent_runtime.chat_views.mission_list",
    "MISSION_PARAMS": "agent_runtime.chat_views.mission_list",
    "operator_conversation": "agent_runtime.chat_views.operator_conversation",
    "operator_session_read": "agent_runtime.chat_views.operator_session_inspection",
    "validate_operator_conversation": "agent_runtime.chat_views.operator_conversation",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
