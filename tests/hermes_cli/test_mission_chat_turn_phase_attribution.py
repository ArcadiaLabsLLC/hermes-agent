"""Stage 4 — cold-init ATTRIBUTION, not remedy.

Is first-turn-per-profile cold init dominated by duplicate tool-registry probing?
(the storm ran the registry checks more than once, read off repetition patterns
in a shared, pid-less log). Not settled here. These counters exist to say whether
the suspect was even present, and the rows below defend the one property that
makes such a count worth having: **``0`` is a verdict and ABSENT is a shrug, and
the record must never confuse them.**
"""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message

from agent_runtime.chat_turn import mission_chat_phases
from agent_runtime.chat_turn import TURN_PHASES_KEY, TurnPhaseMarks

from tests.hermes_cli.test_mission_chat_budget_payload import (  # type: ignore
    _seed,
    isolate_agent_runtime_root,  # (re-exported fixture)
)
from tests.hermes_cli.test_mission_chat_turn_phases import (  # type: ignore
    _TickClock,
    _args,
    _record_on_disk,
    _streaming_provider,
)
from tests.chat_turn_request import unserved_turn


# --------------------------------------------------------------------------- #
# The registry's probe-round counter                                           #
# --------------------------------------------------------------------------- #
def test_a_pass_that_really_probes_counts_one_round_and_a_cached_pass_counts_none():
    """A round is WORK, not a call.

    The 30 s TTL cache is what makes the second pass free; counting it would
    inflate exactly the number the "is cold init duplicate probing?" decision
    turns on, and inflate it in the direction that argues for the remedy.
    """

    from tools import registry as registry_module

    probes = {"n": 0}

    def _check():
        probes["n"] += 1
        return True

    # A private registry instance and a closure nothing else holds: this row
    # must not reach for ``invalidate_check_fn_cache()``, which would clear the
    # TTL cache the WHOLE process shares and hand every later test in the run a
    # cold re-probe of docker/playwright/sockets. The closure is unique, so its
    # cache entry starts absent and is evicted by name below.
    reg = registry_module.ToolRegistry()
    reg.register(
        "phase_probe_tool",
        "phase_probe_toolset",
        {"description": "d", "parameters": {}},
        lambda **kw: "ok",
        check_fn=_check,
    )
    before = registry_module.probe_rounds_this_thread()

    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 1
    assert probes["n"] == 1

    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 1, (
        "a pass served entirely from the TTL cache did no probing and is not a round"
    )
    assert probes["n"] == 1

    cache_key = (_check, registry_module.check_fn_cache_scope())
    registry_module._check_fn_cache.pop(cache_key, None)
    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 2
    assert probes["n"] == 2
    registry_module._check_fn_cache.pop(cache_key, None)
    registry_module._check_fn_last_good.pop(_check, None)


def test_the_counter_is_cumulative_so_overlapping_observers_cannot_reset_each_other():
    """``harness serve`` runs concurrent turns; a shared reset would be a race.

    The turn takes a DIFFERENCE across its own window instead, which is why
    ``set_baseline`` exists and why an unknown baseline yields no key at all.
    """

    marks = TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp")
    marks.set_baseline("registry_probe_rounds", 17)
    marks.count_delta("registry_probe_rounds", 20)
    assert marks.snapshot()["registry_probe_rounds"] == 3


def test_an_unknown_baseline_records_NOTHING_rather_than_a_lifetime_total():
    marks = TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp")
    marks.set_baseline("registry_probe_rounds", None)
    marks.count_delta("registry_probe_rounds", 4096)
    assert "registry_probe_rounds" not in marks.snapshot(), (
        "with no baseline the process's lifetime total is not this turn's count"
    )


# --------------------------------------------------------------------------- #
# ...and the same facts, on a REAL turn's record                               #
# --------------------------------------------------------------------------- #
@pytest.fixture
def attributed_turn(monkeypatch, capsys, isolate_agent_runtime_root):
    """Drive one real turn against a scripted clock."""

    def _factory():
        return TurnPhaseMarks(
            monotonic=_TickClock(), wall_now=lambda: "2026-08-21T21:17:43.400000Z"
        )

    monkeypatch.setattr(mission_chat_phases, "TurnPhaseMarks", _factory)

    from tools import registry as registry_module

    rounds = iter([7, 11])
    monkeypatch.setattr(
        registry_module, "probe_rounds_this_thread", lambda: next(rounds, 11)
    )

    from agent_runtime.chat_tools import chat_lane_bundle as bundle_module

    # Same shape, same window: baseline at the anchor, second read at
    # ``agent_ready``. Scripted rather than measured for the same reason the
    # probe rounds are — this row is about the DELTA arithmetic reaching the
    # record, not about how many bundles this test process happened to build.
    bundle_builds = iter([3, 4])
    monkeypatch.setattr(
        bundle_module, "bundle_builds_this_thread", lambda: next(bundle_builds, 4)
    )

    _seed(
        monkeypatch,
        _streaming_provider(profile_timing={"resident_actor_reused": 0}),
    )
    chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("stage4_turn", stream=True)))
    capsys.readouterr()
    return _record_on_disk(isolate_agent_runtime_root, "stage4_turn")[TURN_PHASES_KEY]


def test_the_turn_records_the_registry_probe_rounds_it_paid_for(attributed_turn):
    """Baseline at the anchor, second read at ``agent_ready``: 11 - 7."""

    assert attributed_turn["registry_probe_rounds"] == 4


def test_the_turn_records_the_visibility_bundle_builds_it_paid_for(attributed_turn):
    """The Stage 1 receipt reaches the durable record: 4 - 3.

    ``agent_runtime.chat_tools.chat_lane_bundle`` resolves the chat lane's visibility once
    per turn and reuses it while the lane's identity holds, so a warm
    steady-state turn should report ``0`` here and a turn that pays for a
    genuine change should report ``1``. Anything above ``1`` means something is
    re-resolving what the bundle was supposed to hold.
    """

    assert attributed_turn["visibility_bundle_builds"] == 1


def test_a_warm_turn_reports_a_HARD_zero_bundle_build_not_an_absence():
    """``0`` is the interesting answer and must be distinguishable from "could
    not ask" — the same rule ``registry_probe_rounds`` obeys."""

    marks = TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp")
    marks.set_baseline("visibility_bundle_builds", 9)
    marks.count_delta("visibility_bundle_builds", 9)
    assert marks.snapshot()["visibility_bundle_builds"] == 0

    unknown = TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp")
    unknown.set_baseline("visibility_bundle_builds", None)
    unknown.count_delta("visibility_bundle_builds", 4096)
    assert "visibility_bundle_builds" not in unknown.snapshot(), (
        "an unaskable counter must stay ABSENT, never report a lifetime total"
    )


def test_a_freshly_constructed_agent_is_reported_COLD(attributed_turn):
    """``resident_actor_reused: 0`` is the runner saying it built one."""

    assert attributed_turn["agent_init_cold"] is True
    # A registry was asked and built one (RT-TURN-AGENT-INIT-COLD-ALWAYS-TRUE).
    assert attributed_turn["agent_init_source"] == "constructed"


@pytest.fixture
def warm_turn(monkeypatch, capsys, isolate_agent_runtime_root):
    monkeypatch.setattr(
        mission_chat_phases,
        "TurnPhaseMarks",
        lambda: TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp"),
    )
    _seed(
        monkeypatch,
        _streaming_provider(profile_timing={"resident_actor_reused": 1}),
    )
    chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("stage4_warm", stream=True)))
    capsys.readouterr()
    return _record_on_disk(isolate_agent_runtime_root, "stage4_warm")[TURN_PHASES_KEY]


def test_a_reused_resident_actor_is_reported_WARM(warm_turn):
    assert warm_turn["agent_init_cold"] is False
    assert warm_turn["agent_init_source"] == "resident"


@pytest.fixture
def no_registry_turn(monkeypatch, capsys, isolate_agent_runtime_root):
    """The stock serve: ``persona_chat.hot_sessions_enabled`` off, so the runner had no registry."""

    monkeypatch.setattr(
        mission_chat_phases,
        "TurnPhaseMarks",
        lambda: TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp"),
    )
    _seed(
        monkeypatch,
        _streaming_provider(profile_timing={"resident_actor_reused": 0, "resident_registry_absent": 1}),
    )
    chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("stage4_no_registry", stream=True)))
    capsys.readouterr()
    return _record_on_disk(isolate_agent_runtime_root, "stage4_no_registry")


def test_a_turn_with_no_resident_registry_says_why_it_is_cold(no_registry_turn):
    """RT-TURN-AGENT-INIT-COLD-ALWAYS-TRUE: every turn of a hot-sessions-off chat reads cold, warm
    caches or not; the record now says there was nothing to reuse, and keeps the runner's fact."""

    phases = no_registry_turn[TURN_PHASES_KEY]
    assert phases["agent_init_cold"] is True
    assert phases["agent_init_source"] == "constructed_no_registry"


@pytest.fixture
def unattributable_turn(monkeypatch, capsys, isolate_agent_runtime_root):
    """A runner that reports no reuse timing at all."""

    monkeypatch.setattr(
        mission_chat_phases,
        "TurnPhaseMarks",
        lambda: TurnPhaseMarks(monotonic=_TickClock(), wall_now=lambda: "stamp"),
    )
    _seed(monkeypatch, _streaming_provider(profile_timing={}))
    chat_turn_message._cmd_mission_chat_message(unserved_turn(_args("stage4_blind", stream=True)))
    capsys.readouterr()
    return _record_on_disk(isolate_agent_runtime_root, "stage4_blind")[TURN_PHASES_KEY]


def test_an_unreported_cold_warm_fact_is_ABSENT_not_false(unattributable_turn):
    """``False`` would claim the turn reused a resident actor. Nobody said that."""

    assert "agent_init_cold" not in unattributable_turn
    assert "agent_init_source" not in unattributable_turn
