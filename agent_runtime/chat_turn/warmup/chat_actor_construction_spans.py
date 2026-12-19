"""The construction ledger: this process's chat-actor construction spans, read against a turn's window."""

from __future__ import annotations

import threading
import time

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"


# ── the construction ledger (chat-turn-prep Stage 6, CP-2's second recorder) ──
#
# ``builds_overlapped`` on a turn record answers "did a snapshot build steal
# time from this turn", and on 2026-09-07 it acquitted or convicted three turns
# by itself. The OTHER thing running in that window has no such receipt: the
# chat-open prewarm for the very root the operator was typing into ran 5,750 ms
# across the whole of turn 1's pre-admit span (plan §0.2) — an LRU eviction
# closing eight OpenAI clients over ~1.1 s, a full ``check_fn`` sweep and a
# ``tool_search`` activation — and the only trace was a log line nobody joins to
# a turn.
#
# So a construction records its span exactly the way
# ``agent_runtime.snapshot_build_ledger`` records a build's: monotonic spans in
# a bounded ring, intersected against the turn's own window, and ``None`` — not
# ``0`` — for a process that has never prewarmed and therefore cannot see the
# lane at all. Stage 7 does not move the eviction this bills; it names it, and
# says a stage for it is written only if this receipt convicts it.
#
# What is NOT a construction: the yields. ``prewarm_chat_actor`` stands down
# before assembling anything when a run is in flight, and a refusal that cost
# nothing must not be counted as a span some turn overlapped.

#: Enough history to cover any turn's window several times over. Bounded so a
#: long-lived serve cannot grow it.
_MAX_CONSTRUCTION_SPANS = 256

class _ConstructionLedger:
    """This process's construction spans: a bounded ring of closed spans and the ones still open.

    Process scope because the GIL a construction holds is process-wide, so every
    turn in the process reads the same ledger.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spans: list[tuple[float, float]] = []
        #: Has this process ever RUN a construction? Distinct from the ring's length
        #: because the ring evicts; once true it stays true, and it is what separates
        #: "none overlapped" from "not observable here".
        self._constructed_any = False
        #: Starts of constructions still running. Counted as overlaps for the same
        #: reason ``snapshot_build_ledger._open`` is (h-chatperf): a turn reads this at
        #: ``stream_done``, and a construction still in flight then was invisible.
        self._open: dict[int, float] = {}

    def record(self, start: float, end: float) -> None:
        with self._lock:
            self._constructed_any = True
            self._spans.append((start, end))
            if len(self._spans) > _MAX_CONSTRUCTION_SPANS:
                del self._spans[:-_MAX_CONSTRUCTION_SPANS]

    def opened(self, span_id: int, start: float) -> None:
        with self._lock:
            self._constructed_any = True
            self._open[span_id] = start

    def closed(self, span_id: int) -> None:
        with self._lock:
            self._open.pop(span_id, None)

    def overlapping(self, window_start: float, window_end: float) -> int | None:
        with self._lock:
            if not self._constructed_any:
                return None
            spans = list(self._spans)
            open_starts = list(self._open.values())
        closed = sum(
            1
            for span_start, span_end in spans
            if span_end >= window_start and span_start <= window_end
        )
        return closed + sum(1 for span_start in open_starts if span_start <= window_end)

    def reset(self) -> None:
        with self._lock:
            self._spans.clear()
            self._open.clear()
            self._constructed_any = False


_CONSTRUCTIONS = _ConstructionLedger()


def record_construction(*, started: float, ended: float) -> None:
    """Record one construction's monotonic span. Never raises.

    A construction that RAISED is recorded: it occupied the process for that
    span whether or not it left an actor resident, and a turn beside it paid the
    same price. Same rule as ``snapshot_build_ledger.record_build``.
    """

    try:
        start = float(started)
        end = float(ended)
    except (TypeError, ValueError):
        return
    if end < start:
        return
    _CONSTRUCTIONS.record(start, end)


def overlapping_constructions(*, start: float, end: float) -> int | None:
    """How many recorded constructions intersect ``[start, end]``.

    ``None`` when this process has never constructed one — the honest answer for
    a CLI child, or for a serve whose hot-session registry is off. ``0`` when it
    has and none touched this window: that is a measurement, and it is the
    answer that acquits the prewarm for a turn.

    Closed interval on both ends, for the same reason
    ``snapshot_build_ledger.overlapping_builds`` uses one: everything around
    this is millisecond-resolution, so the conservative reading is the right one.
    """

    try:
        window_start = float(start)
        window_end = float(end)
    except (TypeError, ValueError):
        return None
    if window_end < window_start:
        return None
    return _CONSTRUCTIONS.overlapping(window_start, window_end)


def reset_construction_spans_for_tests() -> None:
    """Drop every recorded span AND the observed flag. Tests only."""

    _CONSTRUCTIONS.reset()


class ConstructionSpan:
    """Times a construction and records it on exit. Never swallows."""

    __slots__ = ("_started",)

    def __enter__(self) -> ConstructionSpan:
        self._started = time.monotonic()
        _CONSTRUCTIONS.opened(id(self), self._started)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        _CONSTRUCTIONS.closed(id(self))
        try:
            record_construction(started=self._started, ended=time.monotonic())
        except Exception:  # pragma: no cover - an instrument never fails a prewarm
            pass
        return False



def _reset_process_state() -> None:
    """Forget every construction span, as a fresh import has them."""

    _CONSTRUCTIONS.reset()


register_process_state(__name__, _reset_process_state, holds=("_CONSTRUCTIONS",))


__all__ = [
    "ConstructionSpan",
    "overlapping_constructions",
    "record_construction",
    "reset_construction_spans_for_tests",
]
