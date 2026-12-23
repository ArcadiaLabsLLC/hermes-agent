"""Exact operator-chat attachment; existing stores remain authoritative."""
from __future__ import annotations

from typing import Any

from agent_runtime.chat_history import existing_chat
from agent_runtime.chat_history import OperatorConversationRefused, exact_operator_target

__layer__ = "lanes"


def validate_operator_conversation(params: dict[str, Any]) -> dict:
    """Control-path validation must not scan transcript or admission history."""
    exact_operator_target(params)
    history = existing_chat(params["session_id"], client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    return history
