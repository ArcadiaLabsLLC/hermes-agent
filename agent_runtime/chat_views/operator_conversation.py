"""Exact operator-chat attachment; existing stores remain authoritative."""
from __future__ import annotations

from typing import Any

from agent_runtime.chats import existing_persona_chat_messages
from agent_runtime.chats import OperatorConversationRefused, exact_operator_target

__layer__ = "lanes"


def validate_operator_conversation(params: dict[str, Any]) -> dict:
    """Control-path validation must not scan transcript or admission history."""
    exact_operator_target(params)
    history = existing_persona_chat_messages(session_id=params["session_id"], check_only=True,
                                             client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    return history
