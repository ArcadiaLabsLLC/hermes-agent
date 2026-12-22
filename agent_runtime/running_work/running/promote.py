"""Send a running foreground tool call to the background (``promote_to_background``)."""

from __future__ import annotations

from typing import Any

from agent_runtime.running_work.running.rows import work_id_of
from agent_runtime.running_work.running.surface import find_work_row, split_work_id
from agent_runtime.running_work.running.vocabulary import KIND_CHAT_TURN, KIND_TOOL_CALL

__layer__ = "lanes"

__all__ = ["promote_to_background"]


def promote_to_background(work_id: str, tool_call_id: str = "") -> dict[str, Any]:
    """Send a running foreground tool call to the background (``runtime.work.background.promote``).

    ``work_id`` is a chat turn's (``chat_turn:<turn_id>``; ``tool_call_id`` names its ``current_tool``) or a
    foreground ``tool_call`` child's (``tool_call:<turn_id>:<call_id>``). Any other id answers ``status:
    invalid_request``; otherwise ``long_tool_calls.request_promotion`` answers, in the
    process that runs the turn: this one, or the session owner."""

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
    from agent_runtime.running_work.running.owner_calls import send_to_background, turn_on_the_owner

    answer = request_promotion(turn_id, call_id)
    if answer["status"] == "ok" or (row := find_work_row(work_id_of(KIND_CHAT_TURN, turn_id))) is None:
        return answer
    turn = turn_on_the_owner(str((row.get("owner") or {}).get("session_id") or ""), turn_id)
    try:
        return answer if turn is None else send_to_background(turn, call_id)
    except Exception as exc:
        return {"status": "error", "code": "session_owner_silent", "detail": type(exc).__name__}
