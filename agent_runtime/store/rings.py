"""Whoever writes rings; whoever needs what was written sleeps until then.

A ring says that something moved, never what it is: that stands in the writer's own record. One may be lost (a write of a
program that tells nobody), so a sleeper still looks now and then. The chats' process hands its rings on to the serve
(``serve.lifecycle.owner_news``).
"""

from __future__ import annotations

import threading
import time
import uuid
from weakref import WeakSet

from agent_runtime.vocabulary import register_process_state

__layer__ = "models"
__all__ = ["RING_LOG", "RING_OWED", "RING_SCHEDULES", "ring", "rings_heard", "wait_for_a_ring", "wake_on"]

#: The event log has another line; a note of a run or request to settle was written; a schedule was changed.
RING_LOG, RING_OWED, RING_SCHEDULES = "log", "owed", "schedules"

_moved = threading.Condition()
_counts: dict[str, int] = {}
_sleepers: dict[str, WeakSet[threading.Event]] = {}
_life = [uuid.uuid4().hex]  # the counts of another process, or of one restarted, compare with none of these


def _forget() -> None:
    with _moved:
        _counts.clear()  # the sleepers stay: they are whoever still waits
        _life[0] = uuid.uuid4().hex


register_process_state(__name__, _forget, holds=("_counts", "_sleepers", "_life"))


def ring(what: str) -> None:
    with _moved:
        _counts[what] = _counts.get(what, 0) + 1
        sleepers = tuple(_sleepers.get(what, ()))
        _moved.notify_all()
    for sleeper in sleepers:
        sleeper.set()


def wake_on(what: str, sleeper: threading.Event) -> None:
    """Set *sleeper* at each ring of *what*, as long as somebody keeps it."""
    with _moved:
        _sleepers.setdefault(what, WeakSet()).add(sleeper)


def rings_heard() -> dict[str, int | str]:
    with _moved:
        return {"life": _life[0], **_counts}


def wait_for_a_ring(heard: dict[str, int | str], within: float) -> dict[str, int | str]:
    """:func:`rings_heard` once it differs from *heard*, or after *within* seconds."""
    until = time.monotonic() + within
    with _moved:
        while (now := {"life": _life[0], **_counts}) == heard and (left := until - time.monotonic()) > 0:
            _moved.wait(left)
    return now
