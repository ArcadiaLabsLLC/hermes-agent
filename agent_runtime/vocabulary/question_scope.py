"""One question, one reading: inside :func:`one_reading` a fact asked for twice is read once.

A list answers the same few questions per agent (who is stored, what its profile holds, whether the shared skills are
the shipped ones). Nothing outlives the block, so the next question reads everything again. Never around a write, and
never for who may see what: that is asked where it is used. What is answered is shared: callers copy, never change it.
A stdlib-only leaf.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, TypeVar

__layer__ = "models"
__all__ = ["in_one_reading", "one_reading", "read_once", "reading_of_its_own", "real_path"]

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


@contextmanager
def reading_of_its_own() -> Iterator[None]:
    """:func:`one_reading` for a guard: what an enclosing block has read is not taken for how things are now."""

    token = _READ.set({})
    try:
        yield
    finally:
        _READ.reset(token)


def in_one_reading() -> bool:
    return _READ.get() is not None


def read_once(key: Hashable, read: Callable[[], _T]) -> _T:
    """*read*'s answer, from this block when *key* was asked before; outside a block it is read every time. *key* names
    everything the answer depends on: the fact, and the folder or home it is read from."""

    answers = _READ.get()
    if answers is None:
        return read()
    if key not in answers:
        answers[key] = read()
    return answers[key]


def real_path(path: str | os.PathLike[str]) -> str:
    """``os.path.realpath``, which looks at the disk for each folder of the path, at each of them letting another thread
    take over. Inside a block each folder is looked at once, whatever lies below it."""

    spelled = os.fspath(path)
    # Windows asks the system for the whole path at once, and it alone knows the spelling.
    # MUTATION: drop the ``..`` test and test_a_real_path_is_the_systems_own reddens.
    if os.name == "nt" or not in_one_reading() or not spelled.startswith("/") or spelled != os.path.normpath(spelled):
        return read_once(("real path", spelled), lambda: os.path.realpath(spelled))
    return read_once(("real path", spelled), lambda: _real_path(spelled))


def _real_path(spelled: str) -> str:
    above, name = os.path.split(spelled)
    if not name or os.path.islink(spelled):
        return os.path.realpath(spelled)
    return os.path.join(real_path(above), name)
