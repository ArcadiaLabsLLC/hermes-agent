"""Reads a monitor's recorded observations into one bounded EVIDENCE window (``evidence.build_evidence``), for an
Episode's turn (``trigger``) and for a scheduled look (``look``)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

from .evidence import DEFAULT_MAXIMUM_BYTES, MAXIMUM_SPAN, EvidenceRefused, EvidenceWindow, build_evidence
from .feed import Observation
from .store import LensStore
from .store_values import from_ms

__layer__ = "lanes"

#: The window is halved this many times before the turn goes without it.
_SHRINKS = 12


def read_evidence(store: LensStore, monitor_id: str, feed_ids: Sequence[str], *, now: datetime, span: timedelta,
                  maximum_bytes: int = DEFAULT_MAXIMUM_BYTES) -> EvidenceWindow | None:
    """The window of *span* ending now (seven days at most), oldest first, halved until it fits ``maximum_bytes``:
    the oldest go first. None if it never fits."""

    end = now + timedelta(milliseconds=1)
    span = min(MAXIMUM_SPAN, span)
    observations = [
        Observation(monitor_id=monitor_id, feed_id=feed_id, sequence=row["sequence"],
                    observed_at=from_ms(row["observed_ms"]), received_at=from_ms(row["received_ms"]),
                    value=row["value"], gap=row["gap"])
        for feed_id in feed_ids
        for row in store.observations(monitor_id, feed_id, start=end - span, end=end)
    ]
    for _ in range(_SHRINKS):
        try:
            return build_evidence(observations, monitor_id=monitor_id, feed_ids=feed_ids,
                                  start=end - span, end=end, maximum_bytes=maximum_bytes)
        except EvidenceRefused as refused:
            if refused.code != "byte_budget":
                return None
            span /= 2
    return None
