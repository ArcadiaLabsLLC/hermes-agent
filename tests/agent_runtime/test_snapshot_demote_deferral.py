"""Stage 5: a demote-cadence core build stands aside for a live agent run.

``planned/chat-turn-prep-cost.md`` §5 Stage 5. ``builds_overlapped`` was already
on the record and the correlation was already argued from live data — §2.5
(a led build billing ``build_ms=3979`` of in-process CPU during the 4a80f05e
turn) and Stage 2a item 7 (turns overlapping a readiness walk billing
1,796/2,343 ms against 453 ms for a non-overlapping one). What was missing was
the yield.

These pin the three properties that make the yield safe rather than merely
present:

* it fires on the DEMOTE cadence only — not on boot, hydrate, or the
  ``full_core`` lane a consumer is actually waiting on;
* it is BOUNDED by a constant, so a back-to-back operator cannot starve the
  launcher's HUD; and
* the bound is that constant's value, not a hope about how long a turn runs.

The clock and the sleeper are injected, so the bound is proven at its exact
edge without the suite sleeping for a second.
"""

from __future__ import annotations
from agent_runtime.prompt_observability import chat_turn_resolvers

import pytest

from tests._downstream.split_package_source import patch_where_bound


def test_a_landed_turn_publish_is_counted_and_a_lost_one_is_not(monkeypatch):
    """The release above reads the counter a landed START/END bumps."""

    from agent_runtime.store import events as events_module
    from agent_runtime.chat_turn import turn_activity
    from agent_runtime.chat_turn import ChatTurnPresence

    before = turn_activity.turn_presence_publishes()
    monkeypatch.setattr(events_module.EventLog, "append", lambda self, event, *a, **k: None)
    presence = ChatTurnPresence()
    started = dict(
        session_id="s", client_message_id="c", turn_id="t",
        persona_id="p", persona_instance_id="i",
    )
    assert presence.publish_started(**started)
    assert turn_activity.turn_presence_publishes() == before + 1

    def _boom(self, event, *a, **k):
        raise TimeoutError("events lock not acquired")

    monkeypatch.setattr(events_module.EventLog, "append", _boom)
    assert not ChatTurnPresence().publish_started(**started)
    assert turn_activity.turn_presence_publishes() == before + 1


# --------------------------------------------------------------------------- #
# chat-turn-prep Stage 6 item 4 — CP-2, built as a RECORDER                     #
# --------------------------------------------------------------------------- #
# §0.2 measured the thing Stage 5 cannot see: turns 1 and 2 spent 3,172 and
# 2,796 ms before ``write_ahead`` with a led build and a 5,750 ms actor prewarm
# running beside them, and neither the deferral nor the prewarm's own yield
# could tell, because both read ``profile_runner._ACTIVE_RUNS``, which
# ``_counted_agent_run`` does not increment until ``ProfileAgentRunner.run()``.
# Stage 7 makes them read the admitted counter. Stage 6 only BUILDS it and
# writes what it sees down: ``admitted_at_exit=`` on this receipt, and
# ``prewarm_overlapped`` on the turn record. Nothing here decides anything.


def test_an_admitted_turn_is_counted_from_the_anchor_and_released_by_ANY_exit():
    """CP-2's counter, at its own unit.

    The window this opens is the one ``agent_runs_in_flight`` cannot see: it
    starts where the turn's monotonic anchor is taken and ends when the handler
    leaves by any path — including the fourteen terminal transitions of the
    commit phase and every refusal above them. A counter that leaked on a raise
    would wedge Stage 7's deferral permanently, so the release is asserted
    through an exception and not only through a clean exit.
    """

    from agent_runtime.chat_turn import turn_activity

    assert turn_activity.chat_turns_admitted() == 0
    with turn_activity.admitted_turn():
        assert turn_activity.chat_turns_admitted() == 1
        with turn_activity.admitted_turn():
            assert turn_activity.chat_turns_admitted() == 2
        assert turn_activity.chat_turns_admitted() == 1
    assert turn_activity.chat_turns_admitted() == 0

    with pytest.raises(RuntimeError):
        with turn_activity.admitted_turn():
            raise RuntimeError("a turn that died inside its admitted window")
    assert turn_activity.chat_turns_admitted() == 0


def test_the_admitted_counter_is_its_OWN_authority_and_not_the_runners():
    """One counter, one meaning. ``agent_runs_in_flight`` keeps its callers and
    its definition (a run inside ``ProfileAgentRunner.run()``); this one counts
    a turn from its anchor. Stage 7 reads ``admitted() or running()`` precisely
    because they are different facts about different spans — collapsing them
    here would delete the distinction the whole stage turns on."""

    from agent_runtime.chat_turn import profile_runner
    from agent_runtime.chat_turn import turn_activity

    with turn_activity.admitted_turn():
        assert turn_activity.chat_turns_admitted() == 1
        assert profile_runner.agent_runs_in_flight() == 0
    with profile_runner._counted_agent_run():
        assert profile_runner.agent_runs_in_flight() == 1
        assert turn_activity.chat_turns_admitted() == 0


# ── Stage 7: the deferral DECIDES on the admitted counter ────────────────────
#
# Stage 6 built CP-2's counter and wrote what it saw onto the receipt
# (``admitted_at_exit=``) while the DECISION stayed ``_agent_runs_in_flight()``
# alone. The row above this block used to assert exactly that boundary
# ("a demote build requested while a turn is admitted but not yet running must
# still proceed today — and this row is the one Stage 7 flips"). This is that
# flip: the four tests below are the same seam read the other way round.


def test_prewarm_overlapped_counts_a_construction_whose_span_intersects():
    """Stage 6's second recorder, sampled exactly the way ``builds_overlapped``
    is: spans on one monotonic clock, intersected with the turn's window.

    §0.2's prewarm ran 5,750 ms across the WHOLE of turn 1's pre-admit span —
    an LRU eviction closing eight OpenAI clients over ~1.1 s, a full ``check_fn``
    sweep, a tool-search activation — and the only trace of it was a log line
    nobody joins to a turn. Stage 7 does not move that eviction; it names it and
    says a stage for it is written only if this receipt bills it. So the receipt
    has to exist first.
    """

    from agent_runtime.chat_turn.engine import chat_actor_construction_spans

    chat_actor_construction_spans.reset_construction_spans_for_tests()
    try:
        assert chat_actor_construction_spans.overlapping_constructions(start=0.0, end=10.0) is None, (
            "a process that has never prewarmed cannot see the lane, and must "
            "say so rather than report a zero"
        )
        chat_actor_construction_spans.record_construction(started=2.0, ended=5.0)
        assert chat_actor_construction_spans.overlapping_constructions(start=0.0, end=1.0) == 0
        assert chat_actor_construction_spans.overlapping_constructions(start=0.0, end=2.0) == 1
        assert chat_actor_construction_spans.overlapping_constructions(start=3.0, end=4.0) == 1
        assert chat_actor_construction_spans.overlapping_constructions(start=5.0, end=9.0) == 1
        assert chat_actor_construction_spans.overlapping_constructions(start=6.0, end=9.0) == 0
    finally:
        chat_actor_construction_spans.reset_construction_spans_for_tests()


def test_a_prewarm_that_stood_DOWN_recorded_no_construction(monkeypatch):
    """A yield is not a construction.

    ``prewarm_chat_actor`` returns ``skipped_turn_active`` before it assembles
    anything when a run is in flight, and billing that as a span would put a
    zero-cost refusal into the count that Stage 7's eviction question turns on.
    """

    from agent_runtime.chat_turn import persona_chat_actor_prewarm as prewarm
    from agent_runtime.chat_turn.engine import chat_actor_construction_spans
    from agent_runtime.chat_turn.warmup import chat_actor_prewarm_outcomes
    from agent_runtime.chats import persona_chat_continuity

    # The registry must be ON or the function answers ``registry_off`` before it ever
    # reaches the yield (the earlier patch named a helper that no longer exists, so
    # this test passed on ``registry_off`` without exercising the stand-down).
    patch_where_bound(monkeypatch, persona_chat_continuity, "persona_chat_runtime_registry", lambda: object())
    from agent_runtime.chat_turn import profile_runner

    patch_where_bound(monkeypatch, profile_runner, "agent_runs_in_flight", lambda: 1)
    chat_actor_construction_spans.reset_construction_spans_for_tests()
    try:
        outcome = prewarm.prewarm_chat_actor("chat-root-that-yields", resolvers=chat_turn_resolvers())
        assert outcome == chat_actor_prewarm_outcomes.OUTCOME_SKIPPED_TURN_ACTIVE
        assert chat_actor_construction_spans.overlapping_constructions(start=0.0, end=10**9) is None
    finally:
        chat_actor_construction_spans.reset_construction_spans_for_tests()


