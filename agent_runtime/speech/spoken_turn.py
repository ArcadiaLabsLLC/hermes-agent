"""A persona turn's reply, sentence by sentence, for the voice reader: ``spoken_sentence`` events
(``{index, text, final}``) on the chat's own stream.

The sentences come from the reply's stream deltas (upstream's ``on_stream_delta``, on a hook worker that may lag
or drop under load). When the turn finalizes (``post_llm_call``, on the turn thread), :func:`finish_spoken_turn`
reconciles them with the visible reply, sends what was not said yet, and marks the last one ``final``. That
happens before the gateway publishes ``message.complete``. A delta the worker delivers later is dropped. The turn's
state rides its agent from ``pre_llm_call`` (:func:`open_spoken_turn`) to the finish.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from agent_runtime.speech.spoken_reply import SpokenReply

__layer__ = "stores"
__all__ = ["finish_spoken_turn", "hear_spoken_delta", "open_spoken_turn"]

_ATTR = "_spoken_turn"

#: ``emit(session_id, payload)``: one ``spoken_sentence`` event to the chat's viewers.
Emit = Callable[[str, dict[str, Any]], Any]


class _SpokenTurn:
    __slots__ = ("closed", "index", "iteration", "lock", "reply")

    def __init__(self, display_text: Callable[[str], str]):
        self.reply = SpokenReply(display_text=display_text)
        self.lock = threading.Lock()
        self.index = 0
        self.iteration: Any = None
        self.closed = False

    def send(self, session_id: str, sentences: list[str], emit: Emit, *, final: bool = False) -> None:
        if final and not sentences:
            sentences = [""]  # the reader ends on ``final`` even when nothing was left to say
        for at, text in enumerate(sentences):
            emit(session_id, {"index": self.index, "text": text, "final": final and at == len(sentences) - 1})
            self.index += 1


def open_spoken_turn(agent: Any, display_text: Callable[[str], str] = str) -> None:
    """A new turn on ``agent``: its sentences start at 0."""
    if agent is not None:
        setattr(agent, _ATTR, _SpokenTurn(display_text))


def hear_spoken_delta(agent: Any, delta: Any, *, iteration: Any, kind: str, emit: Emit) -> None:
    """One reply-text delta: the sentences it completes. A new model call after tools starts a new segment."""
    turn = getattr(agent, _ATTR, None)
    if turn is None or kind != "text" or not isinstance(delta, str):
        return
    with turn.lock:
        if turn.closed:
            return
        sentences = turn.reply.next_segment() if turn.iteration not in (None, iteration) else []
        turn.iteration = iteration
        turn.send(str(agent.session_id or ""), sentences + turn.reply.feed(delta), emit)


def finish_spoken_turn(agent: Any, visible_reply: Any, *, emit: Emit) -> None:
    """The turn's last sentences against its visible reply, the last one ``final``; later deltas are dropped."""
    turn = getattr(agent, _ATTR, None)
    if turn is None:
        return
    with turn.lock:
        if turn.closed:
            return
        turn.closed = True
        reply = visible_reply if isinstance(visible_reply, str) else ""
        turn.send(str(agent.session_id or ""), turn.reply.finish(reply), emit, final=True)
