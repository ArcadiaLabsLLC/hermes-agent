"""One tool call of a turn the session owner runs: what it shows, its Stop and "Send to background", in the owner.

Only the process that runs a turn knows its tool calls (:mod:`~agent_runtime.chat_turn.engine.live_turns`) and can
interrupt one, so the serve asks the owner (``AuthorityClient``) over these plugin calls. A turn is named by its
admission id, which no two turns share. The two that act also name the chat, and act only on a turn of that chat: the
authority has let the caller control the chat it names, and nothing else.

A paired device reaches none of them (``serve_process.gateway_verbs`` does not list them): its account's right to a
row is checked where its own verb lands (``rpc_methods.work``).
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from agent_runtime.chat_turn.engine.authority_client import MAX_TURNS
from agent_runtime.chat_turn.engine.live_turns import interrupt_tool_call, live_turn_view, turn_of_chat

__layer__ = "lanes"
__all__ = ["background_call_rpc", "running_turns_rpc", "stop_call_rpc"]


def running_turns_rpc(params: dict[str, Any]) -> dict[str, Any]:
    """``running.turns {turn_ids}`` -> ``{turns: {id: {view, promotable: [call id]}}}``, those that run here now."""

    from agent_runtime.long_tool_calls import promotable_handle

    ids = params.get("turn_ids")
    if not isinstance(ids, list) or len(ids) > MAX_TURNS or not all(isinstance(each, str) for each in ids):
        raise ValueError("turn_ids is a list of turn ids")
    views = {each: view for each in ids if (view := live_turn_view(each)) is not None}
    return {"turns": {each: {"view": asdict(view), "promotable": [
        call.call_id for call in view.tools if promotable_handle(each, call.call_id)]} for each, view in views.items()}}


def stop_call_rpc(params: dict[str, Any], session_id: str | None) -> dict[str, Any]:
    """``running.stop_call {session_id, turn_id, call_id}``, or ``{session_id, handle}`` for one in the background:
    that call alone ends and its turn goes on. ``{stopped: false}`` when the chat runs no such call."""

    from agent_runtime.long_tool_calls import cancel, chat_key_of_handle
    from agent_runtime.store import chat_of_session_key

    chat, handle = _named(session_id), params.get("handle")
    if handle is not None:
        # MUTATION: skip the chat and one chat's Stop ends another chat's call.
        mine = chat_of_session_key(chat_key_of_handle(str(handle)))[1] == chat
        return {"stopped": mine and cancel(str(handle))["status"] == "cancel_requested"}
    turn, call = str(params.get("turn_id") or ""), str(params.get("call_id") or "")
    return {"stopped": turn_of_chat(turn, chat) and interrupt_tool_call(turn, call, reason="operator_cancel")}


def background_call_rpc(params: dict[str, Any], session_id: str | None) -> dict[str, Any]:
    """``running.background_call {session_id, turn_id, call_id}``: ``long_tool_calls.request_promotion``'s answer."""

    from agent_runtime.long_tool_calls import request_promotion

    turn = str(params.get("turn_id") or "")
    if not turn_of_chat(turn, _named(session_id)):
        return {"status": "error", "code": "not_promotable", "detail": "the chat runs no such turn"}
    return request_promotion(turn, str(params.get("call_id") or ""))


def _named(session_id: str | None) -> str:
    if not session_id:
        raise ValueError("name the chat: pass its session_id")
    return session_id
