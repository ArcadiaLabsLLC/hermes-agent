"""A person waits for an answer while agents compute in the same program, and one thread computes at a time: an agent's
thread stands back for a moment at a few places it passes often (:func:`give_way`, put there by
``serve.lifecycle.turns_stand_back``), so that the answer does not queue behind each of ten chats again and again.

Waited for is a list or an Allow, a Deny, a Stop from the moment it came in (:func:`somebody_waits`). A thread stands back
:data:`AT_ONCE_S` at most, and over time no more than :data:`SHARE` of its time: a turn always goes on, whatever is asked.

The other way round, what a page only shows (:func:`only_shown`) waits until the message a person just sent is with its model:
asked in the same moment, a list of models held the answer back by a second and more. An owner of chats that starts counts as
one (:func:`start_goes_first`), until its first chat can be written in: three agents' details, asked meanwhile, cost it
three seconds.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

__layer__ = "models"
__all__ = ["AT_ONCE_S", "MESSAGE_FIRST_S", "SHARE", "a_message_went", "give_way", "message_first", "message_reached_its_model", "message_sent",
           "only_shown", "somebody_waits", "start_ends_in", "start_goes_first", "start_left", "waits_from_now",
           "works_for_who_waits"]

logger = logging.getLogger(__name__)
AT_ONCE_S = 0.03
#: How long what is only shown waits for one message, and for all that come while it is made.
MESSAGE_FIRST_S = 3.0
MESSAGES_FIRST_S = 5.0
#: How long it waits for a start that never gets there. No message's time: that one is counted after it.
START_FIRST_S = 20.0
#: The first message follows its chat by less, and what is only shown would begin between the two.
_A_MESSAGE_FOLLOWS_S = 0.5
SHARE = 0.25
#: What a thread that was busy elsewhere, or is new, may stand back before its share counts.
_SAVED_AT_MOST_S = 0.25

#: What is only shown may still wait this long, in a list of one: what it waited counts in every thread it asks.
_only_shown: ContextVar[list[Any] | None] = ContextVar("only_shown", default=None)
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


class _Messages:
    """The chats whose message is not with its model yet, each with the time it is waited for no longer: a message that is
    refused late, stopped or put behind a running answer may never get there."""

    def __init__(self) -> None:
        self.until: dict[str, float] = {}
        self.start, self.went = 0.0, False
        self.moved = threading.Condition()


_messages = _Messages()


def message_sent(chat: str) -> None:
    with _messages.moved:
        _messages.until[chat] = time.monotonic() + MESSAGE_FIRST_S


def message_reached_its_model(chat: str) -> None:
    """Also for one that was refused. Called at each request to a model."""
    if chat in _messages.until:
        with _messages.moved:
            _messages.until.pop(chat, None)
            _messages.went = True
            _messages.moved.notify_all()


def start_goes_first() -> None:
    """An owner of chats starts."""
    with _messages.moved:
        _messages.start = time.monotonic() + START_FIRST_S


def start_ends_in(seconds: float) -> None:
    """Its first chat is there (0), or will be by then. Later than it already ends, it never does."""
    with _messages.moved:
        _messages.start = min(_messages.start, time.monotonic() + seconds)
        _messages.moved.notify_all()


def start_left() -> float:
    """How long a start that is under way may still take; none or less: none is."""
    return _messages.start - time.monotonic()


def a_message_went() -> bool:
    """Whether this process' first message is with its model: what a start holds for speed is let go then."""
    return _messages.went


@contextmanager
def only_shown(name: str) -> Iterator[None]:
    """What runs inside is long to compute and only shown: it begins after a message that is on its way, and lets one
    that is sent meanwhile go first at each :func:`message_first` it passes. The log says of *name* when it went on and how long it stood."""
    token = _only_shown.set([MESSAGES_FIRST_S, name])
    try:
        message_first()
        yield
    finally:
        _only_shown.reset(token)


def message_first() -> None:
    """Called where no lock is held, by whatever computes; only what is only shown waits here."""
    may_wait = _only_shown.get()
    if may_wait is None or not (_messages.until or _messages.start):
        return
    came = time.monotonic()
    with _messages.moved:
        # MUTATION: leave it out and test_what_is_only_shown_waits_for_a_start begins with the start.
        while _messages.start and (left := start_left() + _A_MESSAGE_FOLLOWS_S) > 0:
            _messages.moved.wait(left)
        _messages.start = 0.0
        began = now = time.monotonic()
        while True:
            _messages.until = {chat: end for chat, end in _messages.until.items() if end > now}
            # MUTATION: wait without the end and test_a_message_goes_before_what_is_only_shown does. Count each message alone
            # and test_what_is_only_shown_comes_at_last_however_many_are_sent never does.
            left = min(max(_messages.until.values(), default=now), began + may_wait[0]) - now
            if left <= 0:
                break
            _messages.moved.wait(left)
            now = time.monotonic()
        on_its_way = len(_messages.until)
    may_wait[0] -= now - began
    if now > came + 1e-3:
        logger.info("%s goes on, it stood back %d ms; messages still on their way: %d", may_wait[1], (now - came) * 1e3, on_its_way)
