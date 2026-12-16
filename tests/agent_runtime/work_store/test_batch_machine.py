"""The batch → lane → landing state machine (dispatcher plan §3.2, §3.3, §3.5) through ``BatchDispatcher``
over the contract fakes.

Killing mutations (plan §6 B2), each red recorded in the B2 commit body:
* ``BATCH_MOVES`` gains ``(LANDING, APPROVE) → LANDED`` (LANDED without AWAITING_APPROVAL) →
  ``test_approve_is_the_only_door_to_main`` red;
* ``AUTOMATABLE[START]`` gains ``BatchAction.LAND`` → ``test_land_and_approve_are_never_automated`` red;
* ``_stop_lane`` releases a RUNNING lane at once instead of waiting → ``test_stop_waits_for_the_running_turn`` red.

RT-BATCH-GATE-RECEIPT (owner ruling 2026-10-18), red recorded in its commit body:
* ``BatchDispatcher.approve`` without ``require_green`` → ``test_approve_refuses_without_a_green_gate_receipt`` red.

RT-BATCH-SETTLE-WHEN-EVERY-LANE-STOPPED, red recorded in its commit body:
* ``advance`` without its ``nothing_to_land`` branch → ``test_no_work_no_landing`` and
  ``test_a_wave_whose_every_lane_stopped_ends_by_itself`` red (the batch stays ``STARTED``).
* ``stop`` of one lane returning ``load`` instead of ``advance`` →
  ``test_a_wave_whose_every_lane_stopped_ends_by_itself`` red (the last lane's stop settles nothing).

RT-FU-A-WAVES-STATUS-READ-NAMES-THE-MOVES-EACH-BATCH-AND-LANE-OFFERS-NOW, red recorded in its commit body:
* ``BatchDispatcher._offered`` returning early, or ``stop`` without its ``lane_refusal`` check →
  ``test_each_verb_refuses_exactly_what_status_does_not_offer`` red.

COMP-WORK-RUN-AGAIN-REUSES-ABORTED-WAVE, red recorded in its commit body:
* ``BatchDispatcher.plan`` without ``ended=`` → ``test_a_stopped_task_run_again_starts_a_new_wave`` red (the
  re-plan gets the aborted id back and start replays the ended wave).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from agent_runtime.work import (
    AUTOMATABLE, BATCH_MOVES, LIVE, Automation, BatchAction, BatchEvent, BatchState, LaneState, automation_allows,
    move,
)
from agent_runtime.work import Budget, Member
from agent_runtime.work import Outcome, RowEnding, RunStatus, Verdict
from agent_runtime.work import Status
from agent_runtime.work import Reason, WorkRefused

from batch_support import WS, FakeLander, FakeManifests, dispatcher, gate, qrow, settings
from contract_fakes import FakeExecutor, FakeSource

ROSTER = [Member("inst-a", "alice", "engineer"), Member("inst-b", "bob", "engineer")]


def rows(*headings: str, assignee: str = "inst-a", per: int = 1, extra: str = ""):
    return [qrow(f"RT-{h[:2].upper()}{i}", heading=h, assignee=assignee, extra=extra) for h in headings for i in range(per)]


def refused(call) -> Reason:
    with pytest.raises(WorkRefused) as caught:
        call()
    return caught.value.reason


def started(source: FakeSource, **kw):
    d = dispatcher(source, roster=ROSTER, **kw)
    batch = d.start(WS, d.plan(WS).id)
    return d, batch


def settle_all(d, batch, verdict=Verdict.DONE):
    for lane in d.load(WS, batch.id).lanes:
        if lane.state is LaneState.RUNNING:
            d.executor.settle(f"{batch.id}:{lane.id}", Outcome(verdict, report="ok"))


def test_approve_is_the_only_door_to_main():
    assert [key for key, to in BATCH_MOVES.items() if to is BatchState.LANDED] == [
        (BatchState.AWAITING_APPROVAL, BatchEvent.APPROVE)]
    for state in BatchState:
        if state is not BatchState.AWAITING_APPROVAL:
            assert refused(lambda: move(BATCH_MOVES, state, BatchEvent.APPROVE)) is Reason.STATE_TRANSITION_INVALID
    lander = FakeLander()
    d, batch = started(FakeSource(rows("Fork-owned")), lander=lander)
    assert refused(lambda: d.approve(WS, batch.id)) is Reason.STATE_TRANSITION_INVALID
    settle_all(d, batch)
    assert d.load(WS, batch.id).state is BatchState.READY_TO_LAND
    assert refused(lambda: d.approve(WS, batch.id)) is Reason.STATE_TRANSITION_INVALID
    landing = d.land(WS, batch.id)
    assert landing.state is BatchState.LANDING and landing.landing.state is LaneState.RUNNING
    assert refused(lambda: d.approve(WS, batch.id)) is Reason.STATE_TRANSITION_INVALID
    d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green: 12 passed", gates=(gate(),)))
    waiting = d.load(WS, batch.id)
    assert waiting.state is BatchState.AWAITING_APPROVAL and waiting.gate_receipts == (gate(),)
    assert waiting.gate == "hermes: exit 0 — === Summary: 3 files, 12 tests passed, 0 failed ==="
    assert lander.pushed == []
    landed = d.approve(WS, batch.id)
    assert landed.state is BatchState.LANDED and landed.landing_sha == "f00dfeed" and lander.pushed == [batch.id]


def test_approve_without_a_bound_lander_refuses_not_built_and_keeps_waiting():
    d, batch = started(FakeSource(rows("Fork-owned")))
    settle_all(d, batch)
    d.land(WS, batch.id)
    d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, gates=(gate(),)))
    assert refused(lambda: d.approve(WS, batch.id)) is Reason.NOT_BUILT
    assert d.load(WS, batch.id).state is BatchState.AWAITING_APPROVAL


def test_a_red_landing_returns_to_ready_to_land_and_lands_again():
    d, batch = started(FakeSource(rows("Fork-owned")))
    settle_all(d, batch)
    d.land(WS, batch.id)
    d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green", gates=(gate(1, "red: test_x"),)))
    again = d.load(WS, batch.id)
    assert again.state is BatchState.READY_TO_LAND and again.gate == "hermes: exit 1 — red: test_x"
    relanded = d.land(WS, batch.id)
    assert relanded.landing_attempt == 2 and relanded.gate_receipts == ()


def test_the_gate_decides_and_the_persona_verdict_is_advisory():
    d, batch = started(FakeSource(rows("Fork-owned")))
    settle_all(d, batch)
    d.land(WS, batch.id)
    d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="all green, trust me"))
    assert d.load(WS, batch.id).state is BatchState.READY_TO_LAND, "no code-run gate: never green"
    d.land(WS, batch.id)
    d.executor.settle(f"{batch.id}:LAND:2", Outcome(Verdict.BLOCKED, report="I think x is red", gates=(gate(),)))
    assert d.load(WS, batch.id).state is BatchState.AWAITING_APPROVAL


def test_approve_refuses_without_a_green_gate_receipt():
    """A batch awaiting approval with no green receipt (a pre-ruling manifest) never reaches the lander."""

    lander, manifests = FakeLander(), FakeManifests()
    d, batch = started(FakeSource(rows("Fork-owned")), lander=lander, manifests=manifests)
    settle_all(d, batch)
    d.land(WS, batch.id)
    d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, report="green: 12 passed"))
    manifests.append(WS, batch.id, [d._batch_line(BatchState.AWAITING_APPROVAL, {"gate": "the persona said green"})],
                     "pre-ruling")
    assert d.load(WS, batch.id).state is BatchState.AWAITING_APPROVAL
    assert refused(lambda: d.approve(WS, batch.id)) is Reason.GATE_NOT_GREEN
    assert lander.pushed == [] and d.load(WS, batch.id).state is BatchState.AWAITING_APPROVAL


def test_land_and_approve_are_never_automated():
    assert all(BatchAction.LAND not in allowed and BatchAction.APPROVE not in allowed
               for allowed in AUTOMATABLE.values())
    assert refused(lambda: automation_allows(Automation.OFF, BatchAction.START)) is Reason.AUTOMATION_OFF
    assert refused(lambda: automation_allows(Automation.PLAN, BatchAction.START)) is Reason.AUTOMATION_OFF
    automation_allows(Automation.START, BatchAction.START)
    off = dispatcher(FakeSource(rows("Fork-owned")), roster=ROSTER)
    assert off.automation(WS) is Automation.OFF
    assert refused(lambda: off.plan(WS, scheduled=True)) is Reason.AUTOMATION_OFF
    plan_id = off.plan(WS).id
    assert refused(lambda: off.start(WS, plan_id, scheduled=True)) is Reason.AUTOMATION_OFF
    on = dispatcher(FakeSource(rows("Fork-owned")), roster=ROSTER, manifests=FakeManifests(settings("start")))
    assert on.start(WS, plan_id, scheduled=True).state is BatchState.STARTED


def test_rows_are_claimed_and_a_lane_settles_its_rows_by_ending():
    source = FakeSource(rows("Fork-owned", "Seams", per=2))
    d, batch = started(source)
    assert all(r.taken is not None and r.taken.who == "persona:inst-a" for r in source.by_ref.values())
    assert [lane.state for lane in batch.lanes] == [LaneState.RUNNING, LaneState.RUNNING]
    first, second = batch.lanes
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE, {first.rows[0]: RowEnding(Verdict.DONE, result="did it"),
                                                              first.rows[1]: RowEnding(Verdict.BLOCKED, question="Q?")}))
    assert first.rows[0] not in source.by_ref
    blocked = source.by_ref[first.rows[1]]
    assert blocked.status is Status.DECISION and blocked.taken is None and "Q?" in blocked.status_body
    d.executor.settle(f"{batch.id}:L2", Outcome(Verdict.FAILED))
    assert all(source.by_ref[r].status is Status.NEEDS_PLAN and source.by_ref[r].taken is None for r in second.rows)
    after = d.load(WS, batch.id)
    assert [(lane.state, lane.done_rows) for lane in after.lanes] == [(LaneState.REPORTED, 1), (LaneState.STOPPED, 0)]
    assert after.state is BatchState.READY_TO_LAND


def test_no_work_no_landing():
    d, batch = started(FakeSource(rows("Fork-owned")))
    settle_all(d, batch, Verdict.FAILED)
    ended = d.load(WS, batch.id)
    assert ended.state is BatchState.ABORTED, "a batch with nothing to land ends instead of staying STARTED"
    assert ended.landing.state is LaneState.PLANNED, "no landing lane is begun"
    assert refused(lambda: d.land(WS, batch.id, persona="inst-a")) is Reason.STATE_TRANSITION_INVALID


def test_a_wave_whose_every_lane_stopped_ends_by_itself():
    source = FakeSource(rows("A-one", "B-two"))
    d, batch = started(source)
    d.stop(WS, batch.id, "L1")
    assert d.load(WS, batch.id).state is BatchState.STARTED, "one lane still runs: the wave is not over"
    d.stop(WS, batch.id, "L2")
    ended = d.load(WS, batch.id)
    assert [lane.state for lane in ended.lanes] == [LaneState.STOPPED, LaneState.STOPPED]
    assert ended.state is BatchState.ABORTED and ended.wire()["state"] == "ABORTED"
    assert all(r.taken is None for r in source.by_ref.values())
    assert refused(lambda: d.stop(WS, batch.id)) is Reason.STATE_TRANSITION_INVALID


def test_a_stopped_task_run_again_starts_a_new_wave():
    source = FakeSource(rows("A-one"))
    d, batch = started(source)
    assert d.stop(WS, batch.id).state is BatchState.ABORTED
    ref = batch.lanes[0].rows[0]
    # Run again → Ready, as Edit's status review writes it.
    source.by_ref[ref] = replace(source.by_ref[ref], status=Status.READY, status_body="")
    again = d.plan(WS)
    assert again.id != batch.id, "an ended wave's id is never planned again"
    assert d.plan(WS).id == again.id, "the fresh id is stable, so start still detects a moved board"
    restarted = d.start(WS, again.id)
    assert restarted.state is BatchState.STARTED and restarted.lanes[0].state is LaneState.RUNNING
    assert source.by_ref[ref].taken is not None
    assert d.load(WS, batch.id).state is BatchState.ABORTED, "the ended wave stays as it was"


def test_lanes_start_under_the_budget():
    source = FakeSource(rows("A-one", "B-two", "C-three"))
    d, batch = started(source, budget=Budget(max_lanes=2))
    assert [lane.state for lane in batch.lanes] == [LaneState.RUNNING, LaneState.RUNNING, LaneState.CLAIMED]
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE))
    assert d.load(WS, batch.id).lanes[2].state is LaneState.RUNNING
    heavy = FakeSource(rows("A-one", "B-two", extra=" on the daily branch"))
    _d2, batch2 = started(heavy)
    assert [lane.state for lane in batch2.lanes] == [LaneState.RUNNING, LaneState.CLAIMED]
    quiet = FakeSource(rows("A-one", extra=" a flaky test"))
    _d3, batch3 = started(quiet, box_idle=False)
    assert batch3.lanes[0].state is LaneState.CLAIMED


def test_a_sequenced_lane_waits_for_the_lane_it_follows():
    shared = [qrow("RT-A", heading="A", files=["agent_runtime/x.py"], assignee="inst-a"),
              qrow("RT-B", heading="B", files=["agent_runtime/x.py"], assignee="inst-a")]
    d, batch = started(FakeSource(shared))
    assert [(lane.state, lane.lane.after) for lane in batch.lanes] == [(LaneState.RUNNING, ()), (LaneState.CLAIMED, ("L1",))]
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE))
    assert d.load(WS, batch.id).lanes[1].state is LaneState.RUNNING


def test_stop_waits_for_the_running_turn():
    source = FakeSource(rows("Fork-owned"))
    d, batch = started(source)
    lane = batch.lanes[0]
    d.executor.statuses[lane.run_id] = RunStatus.RUNNING
    stopping = d.stop(WS, batch.id, "L1")
    assert stopping.lanes[0].state is LaneState.RUNNING and stopping.lanes[0].stop_requested
    assert source.by_ref[lane.rows[0]].taken is not None, "a running turn keeps its claim until it ends"
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.BLOCKED, {lane.rows[0]: RowEnding(Verdict.BLOCKED, question="?")}))
    row = source.by_ref[lane.rows[0]]
    assert row.status is Status.DEFERRED and row.taken is None and row.status_body.startswith("stopped")
    assert d.load(WS, batch.id).lanes[0].state is LaneState.STOPPED


def test_stopping_the_lanes_turn_ends_the_row_exactly_as_the_boards_stop_does():
    """RT-TWO-STOPS-ONE-RUNNING-TASK: Stop on the board, or Stop on the lane's turn in Activity — one ending."""
    from agent_runtime.work import outcome_of

    def ending(stop_on_board: bool, payload: dict):
        source = FakeSource(rows("Fork-owned"))
        d, batch = started(source)
        lane = batch.lanes[0]
        d.executor.statuses[lane.run_id] = RunStatus.RUNNING
        if stop_on_board:
            d.stop(WS, batch.id, "L1")
        d.executor.settle(f"{batch.id}:L1", outcome_of(0, payload, lane.rows))
        row, after = source.by_ref[lane.rows[0]], d.load(WS, batch.id)
        return row.status, row.status_body, row.taken, after.lanes[0].state, after.state

    # The board's Stop waits for the turn, which ends with no report; Activity's Stop ends the turn itself,
    # and its settle says so (``stopped: true``) — the dispatcher is told nothing else.
    board = ending(True, {"ok": True, "reply": "half a reply"})
    activity = ending(False, {"ok": True, "stopped": True, "execution_state": "stopped", "reply": "half a reply"})
    assert board == (Status.DEFERRED, board[1], None, LaneState.STOPPED, BatchState.ABORTED)
    assert "stopped — operator stop" in board[1]
    assert activity == board


def test_a_stopped_turn_that_got_its_report_out_keeps_it_and_an_unstopped_one_still_fails():
    from agent_runtime.work import REPORT_INFO, outcome_of

    ref = rows("Fork-owned")[0].ref
    report = f"```{REPORT_INFO}\nverdict: done\nresult: shipped\n```"
    assert outcome_of(0, {"ok": True, "stopped": True, "reply": report}, (ref,)).verdict is Verdict.DONE
    assert outcome_of(0, {"ok": True, "reply": "no report"}, (ref,)).verdict is Verdict.FAILED
    assert outcome_of(0, {"ok": True, "stopped": "yes", "reply": ""}, (ref,)).verdict is Verdict.FAILED


def test_stop_releases_a_lane_that_has_not_begun_and_abort_releases_every_claim():
    source = FakeSource(rows("A-one", "B-two", "C-three"))
    d, batch = started(source, budget=Budget(max_lanes=1))
    claimed = batch.lanes[1]
    assert d.stop(WS, batch.id, "L2").lanes[1].state is LaneState.STOPPED
    assert source.by_ref[claimed.rows[0]].status is Status.DEFERRED and source.by_ref[claimed.rows[0]].taken is None
    aborted = d.stop(WS, batch.id)
    assert aborted.state is BatchState.ABORTED
    assert all(r.taken is None for r in source.by_ref.values())
    assert refused(lambda: d.stop(WS, batch.id)) is Reason.STATE_TRANSITION_INVALID


def test_start_refuses_a_moved_board_and_an_unasked_persona_and_replays():
    source = FakeSource(rows("Fork-owned"))
    d = dispatcher(source, roster=ROSTER)
    stale = d.plan(WS).id
    source.by_ref[qrow("RT-NEW").ref] = qrow("RT-NEW", assignee="inst-a")
    assert refused(lambda: d.start(WS, stale)) is Reason.CONFLICT
    lonely = dispatcher(FakeSource([qrow("RT-A")]), roster=ROSTER)
    plan = lonely.plan(WS)
    assert plan.asks and refused(lambda: lonely.start(WS, plan.id)) is Reason.PERSONA_UNRESOLVED
    assert lonely.start(WS, plan.id, personas={"L1": "inst-b"}).lanes[0].persona == "inst-b"
    fresh = dispatcher(FakeSource(rows("Fork-owned")), roster=ROSTER)
    once = fresh.start(WS, fresh.plan(WS).id)
    assert fresh.start(WS, once.id) == once, "a second start is a replay"


def test_only_the_owner_machine_runs_lands_and_approves():
    source, manifests = FakeSource(rows("Fork-owned")), FakeManifests()
    owner, batch = started(source, manifests=manifests)
    settle_all(owner, batch)
    other = dispatcher(source, manifests=manifests, machine="m-2", roster=ROSTER)
    assert refused(lambda: other.land(WS, batch.id)) is Reason.NOT_OWNER_MACHINE
    assert refused(lambda: other.approve(WS, batch.id)) is Reason.NOT_OWNER_MACHINE
    assert other.status(WS)["batches"][0]["owner_machine"] == "m-1"


def test_one_landing_at_a_time_on_a_machine():
    source, manifests = FakeSource(rows("Fork-owned")), FakeManifests()
    d, first = started(source, manifests=manifests)
    settle_all(d, first)
    d.land(WS, first.id)
    source.by_ref.update({r.ref: r for r in rows("Seams")})
    second = d.start(WS, d.plan(WS).id)
    settle_all(d, second)
    assert refused(lambda: d.land(WS, second.id)) is Reason.LANDING_IN_PROGRESS


def test_status_reads_marks_from_the_rows():
    source = FakeSource(rows("Fork-owned", per=2))
    d, batch = started(source)
    ref, other = batch.lanes[0].rows
    assert d.status(WS, batch.id)["batches"][0]["marks"] == {f"hermes/{ref.id}": "persona:inst-a",
                                                             f"hermes/{other.id}": "persona:inst-a"}
    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.DONE, {ref: RowEnding(Verdict.DONE),
                                                              other: RowEnding(Verdict.BLOCKED, question="?")}))
    marks = d.status(WS, batch.id)["batches"][0]["marks"]
    assert marks == {f"hermes/{ref.id}": "gone", f"hermes/{other.id}": "DECISION"}
    assert refused(lambda: d.status(WS, "BATCH-NOPE00")) is Reason.BATCH_MISSING


def test_a_settle_of_another_run_is_ignored():
    d, batch = started(FakeSource(rows("Fork-owned")))
    executor: FakeExecutor = d.executor
    executor.runs["other:req"] = executor.runs[f"{batch.id}:L1"].__class__(
        "run-x", "other:req", None, "root", "cmid", "now", RunStatus.QUEUED)
    executor.settle("other:req", Outcome(Verdict.DONE))
    assert d.load(WS, batch.id).lanes[0].state is LaneState.RUNNING


def test_the_status_names_each_claimed_rows_execution():
    """RT-FU-THE-BOARD-READ-SAYS-WHETHER-EACH-CLAIMED-TASK-IS-WAITING-RUNNING-OR-SETTLING: hermes folds a
    held row's waiting / running / settling (and the batch's LIVE-ness) on ``status``, so Eternia keeps no
    copy of the fold or of ``LIVE``. Killing mutation: answer every row ``running`` -> red."""
    source = FakeSource(rows("Fork-owned", "Seams"))
    d, batch = started(source)
    first, second = batch.lanes
    facts = lambda: d.status(WS, batch.id)["batches"][0]["row_executions"]
    key = lambda lane: f"hermes/{lane.rows[0].id}"

    d.executor.statuses[first.run_id] = RunStatus.QUEUED
    d.executor.statuses[second.run_id] = RunStatus.RUNNING
    now = facts()
    assert {k: v["execution"] for k, v in now.items()} == {key(first): "waiting", key(second): "running"}
    assert now[key(first)] == {"execution": "waiting", "batch_id": batch.id, "lane_id": "L1",
                               "lane_state": "RUNNING", "batch_state": "STARTED", "live": True}

    d.executor.settle(f"{batch.id}:L1", Outcome(Verdict.BLOCKED, {first.rows[0]: RowEnding(Verdict.BLOCKED, question="?")}))
    d.executor.statuses[second.run_id] = RunStatus.SETTLED
    assert {k: v["execution"] for k, v in facts().items()} == {key(first): "settling", key(second): "settling"}

    d.executor.settle(f"{batch.id}:L2", Outcome(Verdict.DONE, {second.rows[0]: RowEnding(Verdict.DONE)}))
    ended = d.load(WS, batch.id)
    after = facts()
    assert all(fact["batch_state"] == ended.state.value for fact in after.values())
    assert all(fact["live"] is (ended.state in LIVE) for fact in after.values())


def test_a_lane_not_yet_running_waits_and_an_aborted_batch_holds_nothing_live():
    source = FakeSource(rows("A-one", "B-two"))
    d, batch = started(source, budget=Budget(max_lanes=1))
    queued = batch.lanes[1]
    assert queued.state is LaneState.CLAIMED
    fact = d.status(WS, batch.id)["batches"][0]["row_executions"][f"hermes/{queued.rows[0].id}"]
    assert (fact["execution"], fact["lane_state"], fact["live"]) == ("waiting", "CLAIMED", True)
    assert d.stop(WS, batch.id).state is BatchState.ABORTED
    after = d.status(WS, batch.id)["batches"][0]["row_executions"]
    assert all((f["execution"], f["live"], f["batch_state"]) == ("none", False, "ABORTED") for f in after.values())


# ── offers: status names what each verb allows now ────────────────────────


def _scenario(name: str):
    """A fresh dispatcher holding one batch in the named spot, and the batch id status reads."""

    source, manifests = FakeSource(rows("Fork-owned", "Seams")), FakeManifests()
    one_slot = Budget(max_lanes=1) if name in {"started", "stopping"} else None
    d, batch = started(source, manifests=manifests, lander=FakeLander(), budget=one_slot)
    run = lambda lane: d.executor.statuses.__setitem__(lane.run_id, RunStatus.RUNNING)
    if name == "started":  # L1 runs a turn, L2 waits CLAIMED for the one slot, the landing lane is PLANNED
        run(batch.lanes[0])
    elif name == "stopping":  # L1's stop is asked and waits on the turn
        run(batch.lanes[0])
        d.stop(WS, batch.id, "L1")
    elif name in {"ready", "other_machine", "landing_elsewhere", "landing", "awaiting", "awaiting_red",
                  "landed"}:
        settle_all(d, batch)
        if name == "other_machine":
            d = dispatcher(source, manifests=manifests, machine="m-2", roster=ROSTER, lander=FakeLander())
        elif name == "landing_elsewhere":
            source.by_ref.update({r.ref: r for r in rows("Upstream")})
            other = d.start(WS, d.plan(WS).id)
            settle_all(d, other)
            d.land(WS, other.id)
        elif name in {"landing", "awaiting", "awaiting_red", "landed"}:
            d.land(WS, batch.id)
            d.executor.statuses[d.load(WS, batch.id).landing.run_id] = RunStatus.RUNNING
            if name != "landing":
                gates = () if name == "awaiting_red" else (gate(),)
                d.executor.settle(f"{batch.id}:LAND:1", Outcome(Verdict.DONE, gates=gates))
            if name == "awaiting_red":  # a manifest that reached AWAITING_APPROVAL with no green receipt
                manifests.append(WS, batch.id, [d._batch_line(BatchState.AWAITING_APPROVAL, {"gate": "said green"})],
                                 "no-receipt")
            if name == "landed":
                d.approve(WS, batch.id)
    elif name == "aborted":
        d.stop(WS, batch.id)
    return d, batch.id


SCENARIOS = ("started", "stopping", "ready", "other_machine", "landing_elsewhere", "landing", "awaiting",
             "awaiting_red", "landed", "aborted")

#: What status offers, per scenario: batch offer -> None (offered) or the refusal's reason word.
EXPECTED_BATCH = {
    "started": {"land": "state_transition_invalid", "approve": "state_transition_invalid", "abort": None},
    "stopping": {"land": "state_transition_invalid", "approve": "state_transition_invalid", "abort": None},
    "ready": {"land": None, "approve": "state_transition_invalid", "abort": None},
    "other_machine": {"land": "not_owner_machine", "approve": "not_owner_machine", "abort": None},
    "landing_elsewhere": {"land": "landing_in_progress", "approve": "state_transition_invalid", "abort": None},
    "landing": {"land": "state_transition_invalid", "approve": "state_transition_invalid", "abort": None},
    "awaiting": {"land": "state_transition_invalid", "approve": None, "abort": None},
    "awaiting_red": {"land": "state_transition_invalid", "approve": "gate_not_green", "abort": None},
    "landed": {"land": "state_transition_invalid", "approve": "state_transition_invalid",
               "abort": "state_transition_invalid"},
    "aborted": {"land": "state_transition_invalid", "approve": "state_transition_invalid",
                "abort": "state_transition_invalid"},
}


def _status(d, batch_id):
    return d.status(WS, batch_id)["batches"][0]


def _verb(d, batch_id, offer: str, lane: str | None = None):
    def release():
        d.reviewed_action(WS, {"batch_id": batch_id, "request_id": "release", "install_id": "",
                               "_principal": "", "client_scope": "a" * 64, "review_id": _status(d, batch_id)["review_id"]}, release=True)

    calls = {"release": release, "land": lambda: d.land(WS, batch_id), "approve": lambda: d.approve(WS, batch_id),
             "abort": lambda: d.stop(WS, batch_id), "stop": lambda: d.stop(WS, batch_id, lane)}
    try:
        calls[offer]()
    except WorkRefused as refused:
        return refused.reason.value
    return None


def test_status_names_what_each_batch_and_lane_offers_at_every_state():
    """Every batch state the wire shows (and the machine, slot and gate checks) reads its ``offers``; each lane,
    the landing too, offers ``stop`` while it has a stop edge and no stop already asked."""

    seen_lanes = set()
    for name in SCENARIOS:
        d, batch_id = _scenario(name)
        wire = _status(d, batch_id)
        got = {offer: None if entry["offered"] else entry["reason"] for offer, entry in wire["offers"].items()}
        release = {"started": "batch_not_quiescent", "stopping": "batch_not_quiescent",
                   "other_machine": "not_owner_machine"}.get(name, "state_transition_invalid")
        assert got == {**EXPECTED_BATCH[name], "release": release}, name
        assert all(entry["offered"] is (entry["reason"] is None) for entry in wire["offers"].values())
        for lane in (*wire["lanes"], wire["landing"]):
            stop = lane["offers"]["stop"]
            settled = lane["state"] in {"REPORTED", "STOPPED"}
            assert stop["offered"] is (not settled and not lane["stop_requested"]), (name, lane["id"], lane["state"])
            seen_lanes.add((lane["state"], lane["stop_requested"]))
    assert {state for state, _ in seen_lanes} == {state.value for state in LaneState}
    assert ("RUNNING", True) in seen_lanes


def test_each_verb_refuses_exactly_what_status_does_not_offer():
    """Each verb, run on a fresh copy of every scenario, answers what status said: runs when offered, refuses
    with the same reason when not (RT-FU-A-WAVES-STATUS-READ-NAMES-THE-MOVES-EACH-BATCH-AND-LANE-OFFERS-NOW)."""

    for name in SCENARIOS:
        wire = _status(*_scenario(name))
        for offer, entry in wire["offers"].items():
            said = None if entry["offered"] else entry["reason"]
            assert _verb(*_scenario(name), offer) == said, (name, offer)
        for lane in (*wire["lanes"], wire["landing"]):
            stop = lane["offers"]["stop"]
            said = None if stop["offered"] else stop["reason"]
            assert _verb(*_scenario(name), "stop", lane["id"]) == said, (name, lane["id"])
