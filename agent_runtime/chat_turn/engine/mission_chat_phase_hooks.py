"""The phase marks' process-wide hooks: the ``request_sent`` listeners and the trace payloads that carry a mark.

Holds the one declared owner of this process state (``_PhaseHooks`` / ``_HOOKS``), :func:`on_request_sent` and
``_notify_request_sent`` (work a turn defers to its own ``request_sent``), and the trace-marker recognition:
:data:`PHASE_TIMING_PHASE`, ``_trace_marker_steps`` (step -> mark, built once per process) and
:func:`phase_timing_marker_step`, the ONE authority both the marks and the progress sink read.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from agent_runtime.vocabulary import register_process_state
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import _KNOWN_MARKS

__layer__ = "policy"

__all__ = [
    "PHASE_TIMING_PHASE",
    "_notify_request_sent",
    "_trace_marker_steps",
    "on_request_sent",
    "phase_timing_marker_step",
]


class _PhaseHooks:
    """This module's process-wide wiring and memo: the ``request_sent`` listeners and the
    trace-marker map.

    Process scope because the listeners are import-time wiring every turn in the process runs,
    and the marker map is one lazily built memo of a constant table, the same for every turn.
    """

    def __init__(self) -> None:
        #: h-warm-phases: work a turn defers to its own ``request_sent`` (the request has left; the
        #: turn waits on the network). Registered by the module that owns the work, at its import.
        self.request_sent_listeners: list[Callable[[], Any]] = []
        #: ``step`` -> mark name, built on the first marker of the first turn
        #: (:func:`_trace_marker_steps`); None until then.
        self.trace_marker_steps: dict[str, str] | None = None

    def reset(self) -> None:
        """Drop the marker memo; keep the listeners, which are import-time wiring no re-import
        puts back (declarations, not state)."""

        self.trace_marker_steps = None


_HOOKS = _PhaseHooks()
register_process_state(__name__, _HOOKS.reset, holds=("_HOOKS",))


def on_request_sent(listener: Callable[[], Any]) -> None:
    """Run ``listener`` at every turn's ``request_sent`` mark (once per listener; never raises into the turn)."""

    if listener not in _HOOKS.request_sent_listeners:
        _HOOKS.request_sent_listeners.append(listener)


def _notify_request_sent() -> None:
    for listener in tuple(_HOOKS.request_sent_listeners):
        try:
            listener()
        except Exception:
            logging.getLogger(__name__).debug("request_sent listener failed", exc_info=True)


#: The ``phase`` value that identifies a payload on the progress callback as a
#: phase-timing INSTRUMENT rather than a Trace-lane event. See
#: :func:`phase_timing_marker_step`.
PHASE_TIMING_PHASE = "timing"

def _trace_marker_steps() -> dict[str, str]:
    """``step`` → mark name, for the trace payloads this module converts.

    Built lazily: the turn store imports this module on every read of a turn
    record, and ``hermes_constants`` is not something a read path should pay
    for. One dict per process, built on the first marker of the first turn.
    """

    if _HOOKS.trace_marker_steps is None:
        from agent_runtime.observability import CONVERSATION_MARKER_STEPS

        # Only steps naming a KNOWN mark: ``mark()`` raises on an unknown name,
        # and a table drift must not become a turn failure on the progress path.
        _HOOKS.trace_marker_steps = {
            step: mark
            for step, mark in CONVERSATION_MARKER_STEPS.items()
            if mark in _KNOWN_MARKS
        }
    return _HOOKS.trace_marker_steps


def phase_timing_marker_step(payload: Any) -> str | None:
    """The recognized marker ``step`` this payload carries, or ``None``.

    ONE authority for "is this progress payload a phase-timing marker?", read
    by two callers that must never disagree:

    * :func:`mark_from_trace_payload` — the consumer that converts it;
    * :meth:`agent_runtime.agents.identity.progress.ChatProgressSink.emit` — the redaction
      boundary the marker has to cross to REACH that consumer.

    The second caller is here because of a live defect (2026-08-23): the sink
    drops any ``run.progress`` payload carrying none of its Trace-lane signal
    keys, and a timing marker carries none of them by construction. Every live
    turn record therefore lacked ``request_assembled`` while the marker was
    firing correctly one layer down. The sink now recognizes a marker through
    this function and forwards it past that filter — as an instrument, not as a
    Trace event.

    Returns the payload's own step (not the mark name) so a caller can re-emit
    a minimal marker shape built from a value it has just validated against a
    closed set, rather than passing arbitrary payload text through.
    """

    if not isinstance(payload, dict):
        return None
    if payload.get("phase") != PHASE_TIMING_PHASE:
        return None
    step = payload.get("step")
    if not isinstance(step, str):
        return None
    return step if step in _trace_marker_steps() else None

