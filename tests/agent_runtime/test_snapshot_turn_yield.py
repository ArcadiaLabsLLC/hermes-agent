"""h-chatperf: a turn's ``builds_overlapped`` sees a construction that is still running (an open span counts,
not only one that ended)."""

from __future__ import annotations

import time


from agent_runtime.chat_turn import overlapping_constructions
from agent_runtime.chat_turn.engine.chat_actor_construction_spans import ConstructionSpan


def test_a_construction_still_running_counts_as_overlapping():
    now = time.monotonic()
    with ConstructionSpan():
        assert overlapping_constructions(start=now, end=now + 60.0) == 1
    assert overlapping_constructions(start=now, end=now + 60.0) == 1
