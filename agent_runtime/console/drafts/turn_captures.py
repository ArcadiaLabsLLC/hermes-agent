"""The finished persona-chat turn a Console draft is predicted from, on upstream's next-prompt request.

The eternia-harness plugin's ``post_llm_call`` hook (:func:`keep_turn_capture`) runs on the turn thread after a
persona-chat turn's reply. When the drafts service watches that chat (:func:`watch_chats`), the hook freezes the
turn with upstream's ``agent.side_question_request.capture_turn`` and keeps the newest one per chat. Upstream's own
``capture_after_turn`` skips these turns: they run as platform ``tool``, outside its composer platforms.
:func:`predict_draft` spends a kept capture with upstream's ``agent.prompt_suggestion.predict``: one text-only
request on the chat's own model, reading the turn's warm prompt cache (row
``RT-PKG-FORK-JOBS-UPSTREAM-V1-NOW-DOES-ARE-BUILT-ON-UPSTREAMS``, owner 2026-12-19 "1 a").
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from agent_runtime.console.drafts.settings import SuggestionRefused
from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"

#: Chats whose newest turn is kept; the oldest goes first. Each capture holds a copy of the transcript.
CAPTURE_LIMIT = 32

_lock = threading.Lock()
_captures: OrderedDict[str, tuple[str, Any]] = OrderedDict()
_watched: Callable[[str], bool] | None = None


def _reset_turn_captures() -> None:
    global _watched
    with _lock:
        _captures.clear()
        _watched = None


register_process_state(__name__, _reset_turn_captures, holds=("_captures", "_watched"))


def watch_chats(watched: Callable[[str], bool] | None) -> None:
    """Which chats' turns to keep: *watched* answers for a root chat session id (``None`` keeps none)."""
    global _watched
    with _lock:
        _watched = watched
        if watched is None:
            _captures.clear()


def keep_turn_capture(*, conversation_history: Any = None, turn_id: Any = None, **_context: Any) -> None:
    """``post_llm_call``: keep this persona-chat turn's request inputs when its chat is watched."""
    from agent_runtime.vocabulary import current_persona_turn_agent, current_turn_origin

    agent, origin = current_persona_turn_agent(), current_turn_origin()
    if agent is None or not origin or not origin.get("chat_session_id") or not isinstance(conversation_history, list):
        return
    chat = origin["chat_session_id"]
    watched = _watched
    if watched is None or not watched(chat):
        return
    from agent.side_question_request import capture_turn

    capture = capture_turn(agent, conversation_history, str(turn_id or ""))
    with _lock:
        _captures[chat] = (origin.get("turn_id") or "", capture)
        _captures.move_to_end(chat)
        while len(_captures) > CAPTURE_LIMIT:
            _captures.popitem(last=False)


def predict_draft(chat_session_id: str, turn_id: str) -> dict:
    """The draft for *chat_session_id*'s turn *turn_id*: ``{"text", "provider", "model"}``, ``text`` None when
    the model offers none. Refused ``context_unavailable`` when that turn was not kept (a newer turn replaced it,
    or nobody watched the chat when it ended)."""
    from agent.prompt_suggestion import predict

    with _lock:
        kept = _captures.get(chat_session_id)
    if kept is None or kept[0] != turn_id:
        raise SuggestionRefused("context_unavailable")
    capture = kept[1]
    model, provider = (tuple(capture.runtime or ()) + (None, None))[:2]
    return {"text": capture.context.copy().run(predict, capture), "provider": provider, "model": model}
