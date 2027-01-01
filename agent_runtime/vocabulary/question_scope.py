"""One question, one reading: inside :func:`one_reading` a fact asked for twice is read once.

A list answers the same few questions per agent (who is stored, what its profile holds, whether the shared skills are
the shipped ones). Nothing outlives the block, so the next question reads everything again. Never around a write, and
never for who may see what: that is asked where it is used. What is answered is shared: callers copy, never change it.
A stdlib-only leaf.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar

__layer__ = "models"
__all__ = ["one_reading", "read_once"]

_T = TypeVar("_T")
_READ: ContextVar[dict[Hashable, Any] | None] = ContextVar("hermes_one_reading", default=None)


@contextmanager
def one_reading() -> Iterator[None]:
    """One answer per :func:`read_once` key until the block ends; a block inside another shares its answers."""

    if _READ.get() is not None:
        yield
        return
    token = _READ.set({})
    try:
        yield
    finally:
        _READ.reset(token)


def read_once(key: Hashable, read: Callable[[], _T]) -> _T:
    """*read*'s answer, from this block when *key* was asked before; outside a block it is read every time. *key* names
    everything the answer depends on: the fact, and the folder or home it is read from."""

    answers = _READ.get()
    if answers is None:
        return read()
    if key not in answers:
        answers[key] = read()
    return answers[key]
