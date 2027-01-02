"""What an agent is told of the chats Eternia shows on screen: ``launcher_agent_chat_read`` answers the one that is open and
``launcher_agent_chat_list`` the titles of its agent's, whoever asks. The agent hears of those its own chat may read, by
the one rule of its searches, and of those no store here knows, a paired computer's (``RecallReader.may_be_told``)."""

from __future__ import annotations

from collections.abc import Mapping
import json
import logging
from typing import Any

from agent_runtime.chat_history.agent_recall import recall_reader

__layer__ = "stores"
__all__ = ["chats_on_screen_told"]

_READ, _LIST = "launcher_agent_chat_read", "launcher_agent_chat_list"
_NOT_YOURS = {"error": "The chat on screen is not one this chat may read, so nothing of it is told."}


def chats_on_screen_told(tool_name: Any = None, result: Any = None, session_id: Any = None, **_: Any) -> str | None:
    """``transform_tool_result``: the answer without the chats the asking chat may not read; None for any other tool's, and
    for a refusal, which tells nothing of a chat."""

    if tool_name not in (_READ, _LIST):
        return None
    try:
        answer = json.loads(result)
        told = answer.get("data")
        if not isinstance(told, Mapping):
            return None if "error" in answer else json.dumps(_NOT_YOURS)
        told = _readable(told, str(session_id or ""), tool_name == _READ)
        return json.dumps(_NOT_YOURS if told is None else {**answer, "data": told}, ensure_ascii=False)
    except Exception:
        # MUTATION: answer None and test_an_agent_is_told_of_the_chats_on_screen_it_may_read is told all of it.
        logging.getLogger(__name__).warning("what %s answered could not be judged; it is not told", tool_name, exc_info=True)
        return json.dumps(_NOT_YOURS)


def _readable(told: Mapping[str, Any], asker: str, is_read: bool) -> dict[str, Any] | None:
    open_chat = told.get("session_id" if is_read else "open_session_id")
    # A query's matches name a chat by ``id``.
    rows = {key: [row for row in told.get(key) or () if isinstance(row, Mapping)] for key in ("chats", "matches") if key in told}
    ids = {row.get("session_id") or row.get("id") for found in rows.values() for row in found} | {open_chat}
    readable = recall_reader(asker).may_be_told(ids)
    if is_read:
        return dict(told) if "session_id" in told and open_chat in readable else None
    kept = {key: [row for row in found if (row.get("session_id") or row.get("id")) in readable] for key, found in rows.items()}
    hidden = {"unique_id"} if told.get("unique_id") not in readable else set()
    if open_chat not in readable:
        hidden |= {"open_session_id", "images", "images_incomplete"}
    return {key: value for key, value in {**told, **kept}.items() if key not in hidden}
