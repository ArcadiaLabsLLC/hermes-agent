"""Send a running foreground tool call to the background (``promote_to_background``)."""

from __future__ import annotations

from typing import Any

from agent_runtime.running_work.running.surface import split_work_id
from agent_runtime.running_work.running.vocabulary import KIND_CHAT_TURN, KIND_TOOL_CALL

__layer__ = "lanes"

__all__ = ["promote_to_background"]


def promote_to_background(work_id: str, tool_call_id: str = "") -> dict[str, Any]:
    """Send a running foreground tool call to the background (``runtime.work.background.promote``).

    ``work_id`` is a chat turn's (``chat_turn:<turn_id>``; ``tool_call_id`` names its ``current_tool``) or a
    foreground ``tool_call`` child's (``tool_call:<turn_id>:<call_id>``). Any other id answers ``status:
    invalid_request``; otherwise chat-tools' ``request_promotion`` answers."""

    kind, stable = split_work_id(str(work_id or ""))
    if kind == KIND_CHAT_TURN:
        turn_id, call_id = stable, str(tool_call_id or "")
    elif kind == KIND_TOOL_CALL and not stable.startswith("bg:"):
        turn_id, _sep, call_id = stable.partition(":")
    else:
        turn_id = call_id = ""
    if not turn_id or not call_id:
        return {"status": "invalid_request"}
    from agent_runtime.long_tool_calls import request_promotion

    return request_promotion(turn_id, call_id)
