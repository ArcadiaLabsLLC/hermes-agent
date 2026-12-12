"""Whether a recorded process is still the same process: the one stale-owner verdict.

Work that outlives a call records its owner as ``(pid, start ticks)``: running-work's lanes, the
dispatch store's rows, a build's writer, a long tool call's checkpoint, a discussion attempt. A
later reader asks one question of that pair — is the pid alive, and is it the process that
started at those ticks — and every reader gets the same answer from :func:`same_process`.

Liveness is upstream's non-signalling probe through the doors onto upstream
(:func:`agent_runtime.upstream_doors.pid_exists`); the start time is the serve register's unit
(:func:`agent_runtime.vocabulary.process_start.process_start_ticks`, an int). A baseline is
compared in that unit only: a float from :func:`~agent_runtime.vocabulary.process_start.process_started`
is a different clock and is never passed here.

Only :attr:`ProcessIdentity.DEAD` and :attr:`ProcessIdentity.RECYCLED` prove the recorded
process is gone. "No baseline" and "start time unreadable" are an absence of proof, and lead to
the opposite action: keep the row and admit it is unverified. Collapsing the two once let a probe
hiccup delete a running build from the operator's HUD as a "recycled PID".
"""

from __future__ import annotations

import os
from enum import StrEnum

from agent_runtime.upstream_doors import pid_exists
from agent_runtime.vocabulary.process_start import process_start_ticks

__layer__ = "models"

__all__ = ["ProcessIdentity", "same_process", "this_process"]


class ProcessIdentity(StrEnum):
    """One verdict on a recorded ``(pid, start ticks)``."""

    VERIFIED = "verified"
    DEAD = "dead"
    RECYCLED = "recycled"
    NO_BASELINE = "no_baseline"
    START_TIME_UNREADABLE = "start_time_unreadable"

    @property
    def gone(self) -> bool:
        """Proof the recorded process is no longer running: dead, or its pid now holds another process."""
        return self in (ProcessIdentity.DEAD, ProcessIdentity.RECYCLED)

    @property
    def verified(self) -> bool:
        """Proof the recorded process is the one running under its pid."""
        return self is ProcessIdentity.VERIFIED


def same_process(pid: object, baseline: object) -> ProcessIdentity:
    """The verdict on ``pid`` against the start ticks recorded with it (``None``: none recorded).

    Both are values read off a record. A pid that is not a positive int names no process
    (:attr:`~ProcessIdentity.DEAD`); a baseline that is not an int is unreadable."""
    try:
        pid_int = int(pid)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return ProcessIdentity.DEAD
    if pid_int <= 0:
        return ProcessIdentity.DEAD
    try:
        alive = bool(pid_exists(pid_int))
    except Exception:
        return ProcessIdentity.START_TIME_UNREADABLE
    if not alive:
        return ProcessIdentity.DEAD
    if baseline is None:
        return ProcessIdentity.NO_BASELINE
    observed = process_start_ticks(pid_int)
    if observed is None:
        return ProcessIdentity.START_TIME_UNREADABLE
    try:
        expected = int(baseline)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return ProcessIdentity.START_TIME_UNREADABLE
    return ProcessIdentity.VERIFIED if observed == expected else ProcessIdentity.RECYCLED


def this_process() -> tuple[int, int | None]:
    """``(pid, start ticks)`` for this process: what an owner records. ``None`` ticks is an unreadable
    probe, which a later :func:`same_process` reads as unproven, never as "not ours"."""
    pid = os.getpid()
    return pid, process_start_ticks(pid)
