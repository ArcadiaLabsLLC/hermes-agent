"""What the operator sees of a chat: the chat a console call addresses and the mission list.

The door of the fork feature ``chat-views``: the serve's RPC methods, the harness CLI and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``operator_conversation.py``: validates the exact operator chat a console call addresses.
- ``mission_list.py``: one live projection for the mission deck, attention list, exact navigation and list notices.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "list_missions": "agent_runtime.chat_views.mission_list",
    "mission_changes": "agent_runtime.chat_views.mission_list",
    "MISSION_PARAMS": "agent_runtime.chat_views.mission_list",
    "operator_conversation": "agent_runtime.chat_views.operator_conversation",
    "validate_operator_conversation": "agent_runtime.chat_views.operator_conversation",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
