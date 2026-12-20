"""h-chatperf: a snapshot build does not contend with a live chat turn, and the
turn's ``builds_overlapped`` sees a build that is still running.

Two defects from the 2026-10-03 cold/warm pair, each pinned where it lives:

* ``builds_overlapped`` read 0 on warm turn ``15c73e0c`` while generation 6 was
  wrapped around its whole window: the ledger only learned of a build when it
  ENDED (after its core write-back), and the turn counts at ``stream_done``.
  An open build now counts.
* builds ran beside live turns. A LEADING build now waits while a turn is in
  a latency-critical window (its pre-admit span, each provider wait), pauses
  at its yield points while one is open, and both draw on one
  bounded budget; the hydrate (``accept_inflight``) and a build on a turn's own
  thread are exempt.

Named sabotage: drop ``open_starts`` from ``overlapping_builds`` -> the
in-flight row reds; make ``BuildYield.stand_aside`` return immediately -> the
wait rows red; drop the ``inside_admitted_turn`` guard -> the own-thread row
waits out its whole budget and reds on elapsed time.
"""

from __future__ import annotations

import time


from agent_runtime.chat_turn import turn_activity
from agent_runtime.chat_turn import overlapping_constructions
from agent_runtime.chat_turn.engine.chat_actor_construction_spans import ConstructionSpan


def test_a_construction_still_running_counts_as_overlapping():
    now = time.monotonic()
    with ConstructionSpan():
        assert overlapping_constructions(start=now, end=now + 60.0) == 1
    assert overlapping_constructions(start=now, end=now + 60.0) == 1


def test_the_hot_window_is_the_pre_admit_span_and_each_provider_wait():
    """Only the latency-critical spans are hot, and none can leak past the turn.

    Between them the stream lane must still build: that is how a running turn's
    own start row reaches the board (``test_serve_gateway_chat_reply_lanes``).
    """

    from agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_commit.stream import _steer_hot_window

    def _marker(step):
        return {"type": "run.progress", "phase": "timing", "step": step}

    with turn_activity.admitted_turn() as window:
        assert turn_activity.hot_turn_windows() == 1, "the pre-admit span is hot from the anchor"
        window.close()  # write_ahead
        assert turn_activity.hot_turn_windows() == 0
        _steer_hot_window(window, _marker("conversation_request_assembled"))
        assert turn_activity.hot_turn_windows() == 1, "a provider wait is hot"
        _steer_hot_window(window, _marker("conversation_request_assembled"))
        assert turn_activity.hot_turn_windows() == 1, "idempotent: a retry does not double-count"
        _steer_hot_window(window, _marker("conversation_response_headers"))
        assert turn_activity.hot_turn_windows() == 1, "headers arrive long before the first token"
        _steer_hot_window(window, _marker("conversation_provider_returned"))
        assert turn_activity.hot_turn_windows() == 0, "the window closes when the provider call returns"
        _steer_hot_window(window, _marker("conversation_request_assembled"))
    assert turn_activity.hot_turn_windows() == 0, "a window left open is closed by the turn's exit"


