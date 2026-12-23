"""Timing spans the instance writer announces, and the one listener that may hear them.

The writer's costly blocks (the bindable check, the chat root, the row write, the event append)
each announce how long they took through :func:`timed_span`. Nothing listens by default, and then a
span returns before it reads the clock, so a snapshot build that writes rows pays nothing. A caller
above the writer that wants the split (the agent create's sub-phase receipt,
``agent_lifecycle.agent_create_phases``) listens for one block with :func:`listening`; the writer never
imports it.

The listener is a context variable, so it is per thread and per task: a create on one serve lane
never bills another lane's writes.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

__layer__ = "models"

__all__ = ["listening", "timed_span"]

#: Hears ``(span key, elapsed ms)`` for each span the writer closes inside :func:`listening`.
SpanListener = Callable[[str, int], None]

_LISTENER: ContextVar[SpanListener | None] = ContextVar("persona_instance_write_span_listener", default=None)


@contextmanager
def listening(listener: SpanListener) -> Iterator[None]:
    """Make ``listener`` hear every span closed inside the block.

    Reset by token rather than by setting ``None`` back, so a nested listener restores the enclosing
    one instead of silencing it."""

    token = _LISTENER.set(listener)
    try:
        yield
    finally:
        _LISTENER.reset(token)


@contextmanager
def timed_span(key: str) -> Iterator[None]:
    """Announce the wrapped block's time under ``key``, or do nothing when no one listens.

    Announced in ``finally``, so a block that raised still reports the time it burned."""

    listener = _LISTENER.get()
    if listener is None:
        yield
        return
    started = time.monotonic()
    try:
        yield
    finally:
        listener(key, int(max(0.0, time.monotonic() - started) * 1000))
