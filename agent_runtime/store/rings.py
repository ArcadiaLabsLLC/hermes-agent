"""Whoever writes rings; whoever needs what was written sleeps until then.

A ring says that something moved, never what it is: that stands in the writer's own record. One may be lost (a write of a
program that tells nobody), so a sleeper still looks now and then.
"""

from __future__ import annotations

import threading
from weakref import WeakSet

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"
__all__ = ["RING_LOG", "RING_OWED", "RING_SCHEDULES", "ring", "wake_on"]

#: The event log has another line; a note of a run or request to settle was written; a schedule was changed.
RING_LOG, RING_OWED, RING_SCHEDULES = "log", "owed", "schedules"

_moved = threading.Lock()
_sleepers: dict[str, WeakSet[threading.Event]] = {}

register_process_state(__name__, lambda: None, holds=("_sleepers",))  # they stay: they are whoever still waits


def ring(what: str) -> None:
    with _moved:
        sleepers = tuple(_sleepers.get(what, ()))
    for sleeper in sleepers:
        sleeper.set()


def wake_on(what: str, sleeper: threading.Event) -> None:
    """Set *sleeper* at each ring of *what*, as long as somebody keeps it."""
    with _moved:
        _sleepers.setdefault(what, WeakSet()).add(sleeper)
