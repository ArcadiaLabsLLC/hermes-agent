"""The reply echo: a thinking summary that only repeats the reply it came with is not reasoning.

Some models write a reasoning summary that is their reply again. Upstream
``agent/turn_response_intake.py::_relay_thinking`` hands it to the progress callback as
``reasoning.available`` after the model response; by then the reply has streamed. A turn keeps
one :class:`ReplyEcho`: it hears the reply's deltas (``said``), forgets them when a tool starts
(``next_response``: the next model response says new words), and
``agent_runtime/chat_turn/engine/profile_runner/progress.py`` drops a summary it
:meth:`ReplyEcho.repeats`, before the trace sink both streams it and stores it. Hermes decides what
is an echo, so neither the live nor the reloaded chat shows a Thinking row that repeats the reply
(RT-FU-A-THINKING-SUMMARY-THAT-REPEATS-THE-REPLY-IS-DROPPED).
"""

from __future__ import annotations

import threading

__layer__ = "models"

__all__ = ["ReplyEcho", "repeats_reply"]

#: The relay bounds a summary at 500 characters (``reasoning_text[:500]``); a summary that long
#: and a prefix of the reply is the reply cut at that bound.
_CUT_SUMMARY = 400


def _words(text: str) -> str:
    return " ".join(text.split()).casefold()


def repeats_reply(summary: str | None, reply: str | None) -> bool:
    """Whether ``summary`` is ``reply`` again: the same words (case and spacing aside), or the reply's
    opening cut at the relay's bound. A short summary that merely opens like the reply is reasoning."""

    said, answer = _words(summary or ""), _words(reply or "")
    if not said or not answer:
        return False
    # MUTATION: return False here and test_a_summary_that_repeats_the_streamed_reply_is_dropped reds.
    return said == answer or (len(said) >= _CUT_SUMMARY and answer.startswith(said))


class ReplyEcho:
    """One turn's reply text for its current model response. Deltas arrive on the provider's
    worker thread and summaries on the loop's, so the text sits behind a lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reply: list[str] = []

    def said(self, delta: str | None) -> None:
        if delta:
            with self._lock:
                self._reply.append(str(delta))

    def next_response(self) -> None:
        with self._lock:
            self._reply.clear()

    def repeats(self, summary: str | None) -> bool:
        with self._lock:
            reply = "".join(self._reply)
        return repeats_reply(summary, reply)
