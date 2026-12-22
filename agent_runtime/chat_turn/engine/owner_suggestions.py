"""A chat's next-message suggestion on the session authority, held to Eternia's suggestion setting.

The session's owner predicts and publishes one by itself after a turn (upstream's ``agent.prompt_suggestion`` and its
``prompt.suggestion`` event). :func:`suggestion_after` stands around each of an agent's turns there and decides:

- ``off``, a setting that does not read, or a turn a person did not write: nothing is predicted, so nothing is spent.
- ``auto``: the owner predicts for the person's turn, the first of a chat and one on a local model included, unless
  the last one was asked for within the setting's cooldown.
- ``manual``: the turn is kept in this process until the person asks (:func:`request_suggestion`).

The setting is the console's; the harness plugin reads it and hands it in.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = ["keep_owner_capture", "request_suggestion", "suggestion_after"]

logger = logging.getLogger(__name__)

#: Chats whose last turn is held here; the oldest goes first. A kept turn holds a copy of its transcript.
_CHATS_MAX = 32


class _LastTurn:
    """One chat's newest turn: whether it still runs, its request when it may get a suggestion, and the suggestion."""

    def __init__(self, agent: Any, submission_id: str | None, asked_at: float | None) -> None:
        self.agent, self.submission_id, self.asked_at = agent, submission_id, asked_at
        self.running, self.setting, self.capture, self.answer = True, {}, None, None
        self.asking = threading.Lock()


_lock = threading.Lock()
_chats: OrderedDict[str, _LastTurn] = OrderedDict()
_turn: ContextVar[_LastTurn | None] = ContextVar("eternia_owner_turn_suggestion", default=None)


def _reset() -> None:
    with _lock:
        _chats.clear()


register_process_state(__name__, _reset, holds=("_chats",))


@contextmanager
def suggestion_after(agent: Any, chat: str, submission_id: str | None) -> Iterator[None]:
    """Around the turn *agent* runs in *chat* (its first id); *submission_id* is the message a person sent, None for
    any other turn."""

    from agent.prompt_suggestion import take_capture

    from agent_runtime.upstream_doors import offer_next_prompt

    with _lock:
        before = _chats.pop(chat, None)
        turn = _chats[chat] = _LastTurn(agent, submission_id, before and before.asked_at)
        while len(_chats) > _CHATS_MAX:
            _chats.popitem(last=False)
    token = _turn.set(turn)
    try:
        yield
    except BaseException:
        turn.capture = None
        raise
    finally:
        _turn.reset(token)
        # MUTATION: drop this line and test_a_suggestion_costs_nothing_while_it_is_off asks the model.
        take_capture(agent)
        if (capture := _due(turn)) is not None:
            offer_next_prompt(agent, capture)
        turn.agent, turn.running = None, False


def keep_owner_capture(setting: Callable[[], Mapping[str, Any]], *, conversation_history: Any = None, turn_id: Any = None,
                       **_context: Any) -> bool:
    """``post_llm_call``, on the turn's thread after its reply: freeze the turn when *setting* wants a suggestion for
    it. False when the turn is not the session authority's."""

    from agent.side_question_request import capture_turn

    turn = _turn.get()
    if turn is None:
        return False
    if turn.submission_id and isinstance(conversation_history, list):
        turn.setting = setting()
        if turn.setting["mode"] != "off":
            turn.capture = capture_turn(turn.agent, conversation_history, str(turn_id or ""))
    return True


def request_suggestion(chat: str, setting: Mapping[str, Any]) -> dict[str, Any]:
    """The person asks for the suggestion of *chat* (its first id) in ``manual``: ``{text, submission_id}``, or
    ``{reason}`` with the words the serve's own suggestions use. One turn is asked for once; asking again answers the
    same. Raises what the model's provider raised."""

    from agent.prompt_suggestion import predict

    if setting["mode"] != "manual":
        return {"reason": "manual_mode_required"}
    with _lock:
        turn = _chats.get(chat)
    if turn is not None and turn.running:
        return {"reason": "turn_active"}
    if turn is None or turn.capture is None:
        return {"reason": "context_unavailable"}
    with turn.asking:
        # MUTATION: ask each time and test_manual_suggests_when_the_person_asks' second press is a second request.
        if turn.answer is None:
            turn.answer = turn.capture.context.copy().run(predict, turn.capture) or ""
    with _lock:
        if _chats.get(chat) is not turn:
            return {"reason": "source_changed"}
    return {"text": turn.answer, "submission_id": turn.submission_id} if turn.answer else {
        "reason": "no_useful_suggestion"}


def _due(turn: _LastTurn) -> Any:
    """The capture the owner predicts from now, or None. One for ``manual`` stays on *turn*."""

    if turn.capture is None or turn.setting["mode"] == "manual":
        return None
    capture, turn.capture = turn.capture, None
    now = time.monotonic()
    # MUTATION: answer ``capture`` always and test_auto_suggests_for_a_persons_turn asks again within the hour.
    if turn.asked_at is not None and now - turn.asked_at < turn.setting["cooldown_seconds"]:
        return None
    turn.asked_at = now
    return capture
