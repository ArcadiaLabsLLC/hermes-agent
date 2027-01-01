"""A person waits for an answer while agents compute in the same program, and one thread computes at a time: an agent's
thread stands back for a moment at a few places it passes often (:func:`give_way`, put there by
``serve.lifecycle.turns_stand_back``), so that the answer does not queue behind each of ten chats again and again.

Waited for is a list or an Allow, a Deny, a Stop from the moment it came in (:func:`somebody_waits`). A thread stands back
:data:`AT_ONCE_S` at most, and over time no more than :data:`SHARE` of its time: a turn always goes on, whatever is asked.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

__layer__ = "models"
__all__ = ["AT_ONCE_S", "SHARE", "give_way", "somebody_waits", "waits_from_now", "works_for_who_waits"]

AT_ONCE_S = 0.03
SHARE = 0.25
#: What a thread that was busy elsewhere, or is new, may stand back before its share counts.
_SAVED_AT_MOST_S = 0.25

_works_for_them: ContextVar[bool] = ContextVar("works_for_who_waits", default=False)
_mine = threading.local()


class _Open:
    """How many requests somebody waits for are open."""

    def __init__(self) -> None:
        self.count, self.lock, self.none = 0, threading.Lock(), threading.Event()
        self.none.set()

    def more(self) -> None:
        with self.lock:
            self.count += 1
            self.none.clear()

    def less(self) -> None:
        with self.lock:
            self.count -= 1
            if not self.count:
                self.none.set()


_open = _Open()


def waits_from_now() -> Callable[[], None]:
    """One more request is open; the answer, called once, closes it."""
    _open.more()
    return _open.less


@contextmanager
def works_for_who_waits() -> Iterator[None]:
    """What runs inside is the work they wait for and never stands back, in a thread it asks too."""
    token = _works_for_them.set(True)
    try:
        yield
    finally:
        _works_for_them.reset(token)


@contextmanager
def somebody_waits() -> Iterator[None]:
    """Somebody waits for what runs inside."""
    answered = waits_from_now()
    try:
        with works_for_who_waits():
            yield
    finally:
        answered()


def give_way() -> None:
    """Called by a thread that computes: at once while nobody waits."""
    # MUTATION: leave out what the thread works for and test_their_own_work_never_stands_back waits for itself.
    if _open.none.is_set() or _works_for_them.get() or asyncio._get_running_loop() is not None:
        return
    now = time.monotonic()
    saved, at = getattr(_mine, "saved", (_SAVED_AT_MOST_S, now))
    # MUTATION: let it save without end, or spend what it has not, and test_a_turn_goes_on_while_lists_are_always_asked
    # finds the turn standing most of its time.
    saved = min(_SAVED_AT_MOST_S, saved + (now - at) * SHARE)
    if saved >= AT_ONCE_S:
        _open.none.wait(AT_ONCE_S)
        ended = time.monotonic()
        saved, now = saved - (ended - now), ended
    _mine.saved = saved, now
