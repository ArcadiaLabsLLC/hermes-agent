"""``BatchDispatcher`` — plan, start, run, stop, land and approve a batch (dispatcher plan §3.1–§3.5).

It holds no state: every call folds the batch from its manifest (``manifest.fold``) and the rows'
claim marks, moves it by the tables in ``machine.py``, and appends ONE manifest line per lane per state
through the W2 writer before or after the side effect it records:

* ``plan`` reads ``WorkSource.ready`` and writes nothing (``batch.planned``);
* ``start`` (manual; a scheduler fire only at ``batch_automation: start``) re-plans, refuses
  ``idempotency_conflict`` when the board moved since the plan, writes the manifest (``STARTED`` + the
  plan + each lane's brief) FIRST — so the W3 engine's ``held`` hook already skips the rows — then claims
  each lane's rows ``persona:<instance_id>`` and starts what the budget allows. A second ``start`` of a
  batch whose manifest exists is a replay that finishes any claim a crash left;
* a lane runs as ONE ``Executor`` assignment of all its rows; its settle writes every row's ending
  (``ROW_ENDINGS``) and the lane line, then advances the batch (``READY_TO_LAND`` when every lane settled
  with work, ``ABORTED`` with reason ``nothing to land`` when every lane settled with none);
* ``stop`` releases a lane that has not begun and WAITS for a running turn (owner ruling 2026-10-18):
  the lane line records ``STOP_REQUESTED`` and the settle ends the lane ``STOPPED``; ``stop`` with no lane
  aborts the batch (every claim released ``DEFERRED``). A stop of the lane's TURN itself (Activity, the
  chat's Stop) ends it at once and settles ``STOPPED`` with the same row ending — ``DEFERRED: stopped —
  operator stop`` (``persona_turn.outcome_of`` reads the settle's ``stopped: true``);
* ``land`` (manual only) runs the landing lane; its settle carries the executor's code-run gate receipts
  (``gate.py``), which alone decide ``AWAITING_APPROVAL`` — the persona's verdict is advisory
  (RT-BATCH-GATE-RECEIPT, owner ruling 2026-10-18). ``approve`` (manual only) is the ONLY door to
  ``LANDED``: it refuses ``gate_not_green`` without a green receipt per slot, and the push is the
  ``Lander``'s (``lander.GitLander``, B5, which re-checks the receipt names the HEAD it pushes; a
  dispatcher built with none refuses ``not_built``). Both hold ``locks.batch_landing_lock``.

The serve's executor is ``lane_executor.BatchLaneExecutor`` (B5): every lane, the landing included, works
in its own worktree beside the slot's clone, as one persona turn there.

Multi-device (§3.5): the machine that started a batch owns it (``owner_machine``); only it runs lanes,
lands or approves (``not_owner_machine``); any machine may read it and ``stop`` (a release is a row op
any writer replays). ``land``, ``approve``, the abort and a lane's ``stop`` refuse through
``machine.batch_refusal`` / ``lane_refusal``, and ``status`` shows the same answers as each batch's and lane's
``offers``. Receipts: ``batch.planned | started | lane_refused | waiting_box | lane_settled |
stop_requested | ready_to_land | landing | awaiting_approval | landing_red | landed | aborted``, beside
the writer's ``work.row_*`` and the executor's ``work.exec_*``.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Protocol

from agent_runtime.work.boards.work_store import receipts
from agent_runtime.work.boards.work_store.brain_skeleton import this_machine
from agent_runtime.work.boards.work_store.executor import (
    CAUSE_OUT_OF_TIME, OPERATOR_STOP_REASON, Assignment, Executor, Outcome, RowEnding, Run, RunStatus, StopReason,
    Verdict,
)
from agent_runtime.work.boards.work_store.grammar import RowRef, Status
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.source import Claimant, WorkSource
from agent_runtime.work.boards.batch.gate import is_green, require_green, slot_gate
from agent_runtime.work.boards.batch.lane_git import slots_of
from agent_runtime.work.boards.batch.machine import (
    BATCH_MOVES, LANE_MOVES, Automation, Batch, BatchAction, BatchEvent, BatchOffer, BatchState, LaneEvent,
    LaneRecord, LIVE, LaneState, automation_allows, batch_refusal, lane_refusal, move, nothing_to_land, offer_wire,
    owner_refusal, ready_to_land, startable,
)
from agent_runtime.work.boards.batch.manifest import (
    BATCH_SUBJECT, LANE_PREFIX, STOP_REQUESTED, ManifestStore, automation_of, brief_path, entry_line, find_batch,
    fold, head, manifest_path,
)
from agent_runtime.work.boards.batch.planner import LANDING_ID, Budget, LaneKind, Member, Plan, plan as make_plan
from agent_runtime.work.boards.batch.usage import lane_usage, usage_index

_ENDED = frozenset({BatchState.ABORTED, BatchState.LANDED})

__layer__ = "lanes"
__all__ = ["ROW_ENDINGS", "BatchDispatcher", "Lander", "UnbuiltLander", "default_dispatcher", "idle_box"]

logger = logging.getLogger(__name__)

_REPORTED = frozenset({Verdict.DONE, Verdict.BLOCKED})
_SETTLED = frozenset({LaneState.REPORTED, LaneState.STOPPED})

#: Executor run status -> the execution word a claimed row shows (``status``'s ``row_executions``).
_RUN_EXECUTION = {RunStatus.QUEUED: "waiting", RunStatus.RUNNING: "running", RunStatus.SETTLED: "settling"}


def _held_rows(lane: Any, *, claimed: Callable[[RowRef], bool]) -> tuple[RowRef, ...]:
    """The rows a lane holds for the board: the plan's before it claims (a row only once claimed), its own
    after; a STOPPED lane already wrote its rows' disposition and released them, so it holds only a row
    still claimed."""
    if lane.state is LaneState.PLANNED:
        return tuple(ref for ref in lane.lane.rows if claimed(ref))
    if lane.state is LaneState.STOPPED:
        return tuple(ref for ref in lane.rows if claimed(ref))
    return tuple(lane.rows)


def row_execution(batch: Any, lane: Any, execution: str | None) -> dict[str, Any]:
    """One held row's execution fact, folded here so no client keeps a copy of the fold or of ``LIVE``.

    ``{execution, batch_id, lane_id, lane_state, batch_state, live}``: ``execution`` is ``settling`` once
    the lane REPORTED or STOPPED, else the lane's run as this machine's executor reports it (queued
    ``waiting``, running ``running``, settled ``settling``), else ``waiting`` for a lane not yet running,
    else ``unknown`` (a running lane whose executor is on another machine); a batch outside ``LIVE``
    answers ``none``."""
    live = batch.state in LIVE
    if not live:
        word = "none"
    elif lane.state in _SETTLED:
        word = "settling"
    elif execution in _RUN_EXECUTION:
        word = _RUN_EXECUTION[execution]
    elif lane.state in (LaneState.PLANNED, LaneState.CLAIMED):
        word = "waiting"
    else:
        word = "unknown"
    return {"execution": word, "batch_id": batch.id, "lane_id": lane.id, "lane_state": lane.state.value,
            "batch_state": batch.state.value, "live": live}
#: The ``ABORTED`` line's reason when every lane settled with nothing to land (RT-BATCH-SETTLE-WHEN-EVERY-LANE-STOPPED).
NOTHING_TO_LAND_REASON = "nothing to land"
_HOLDING_LANDING = frozenset({BatchState.LANDING, BatchState.AWAITING_APPROVAL})
_GATE_TAIL = 1000

#: A row's ending → the one SOURCE write it is (the W3 engine's ``WRITE_BACKS``, over the contract).
ROW_ENDINGS: dict[Verdict, Callable[[WorkSource, RowRef, Claimant, RowEnding], Any]] = {
    Verdict.DONE: lambda src, ref, who, e: src.done(ref, who, e.result or "done", commit=e.commit),
    Verdict.BLOCKED: lambda src, ref, who, e: src.block(ref, who, e.question or "the lane asked no question",
                                                        e.recommend),
    Verdict.STOPPED: lambda src, ref, who, e: src.release(ref, who, Status.DEFERRED,
                                                          f"stopped — {e.reason or 'no reason given'}"),
    Verdict.FAILED: lambda src, ref, who, e: src.release(
        ref, who, Status.NEEDS_PLAN,
        f"batch lane {'ran out of time' if e.cause == CAUSE_OUT_OF_TIME else 'ended without a readable work_report'}"
        f" ({e.reason or 'no detail'})"),
}


class Lander(Protocol):
    def push(self, batch: Batch) -> str:
        """Push the landing lane's branch to ``main`` fast-forward; the landing SHA."""


class UnbuiltLander:
    """A dispatcher built without a lander cannot push: ``approve`` refuses ``not_built`` (the serve's has one)."""

    def push(self, batch: Batch) -> str:
        raise WorkRefused(Reason.NOT_BUILT, "this dispatcher has no lander bound")


@contextmanager
def _one_landing(batch_id: str) -> Iterator[None]:
    """``locks.batch_landing_lock`` as a typed refusal: another landing holds this machine."""

    from agent_runtime.vocabulary import HarnessLockUnavailable
    from agent_runtime.store import batch_landing_lock

    try:
        with batch_landing_lock():
            yield
    except HarnessLockUnavailable as busy:
        raise WorkRefused(Reason.LANDING_IN_PROGRESS, f"{batch_id}: another landing holds this machine") from busy


def idle_box(*, cpu_max: float = 50.0, python_max: int = 20) -> bool:
    """``Dispatching a lane.md`` § 2's two numbers: CPU under 50 % and fewer than 20 python processes."""

    try:
        import psutil
    except ImportError:
        return False
    pythons = sum(1 for p in psutil.process_iter(["name"]) if "python" in str(p.info.get("name") or "").lower())
    return psutil.cpu_percent(interval=0.5) < cpu_max and pythons < python_max


def _all_turn_records() -> list[dict[str, Any]]:
    from agent_runtime.chat_turn import all_mission_chat_turn_records

    return all_mission_chat_turn_records()


def _turn_audit_price(usage: dict[str, Any]) -> dict[str, Any] | None:
    """``chat_verbs.turn_audit``'s pricer: the one price list (Eternia never prices)."""

    from agent_runtime.chats import price_turn_usage

    return price_turn_usage(usage)


def _chosen(ready: list[Any], refs: tuple[RowRef, ...]) -> list[Any]:
    """The READY rows the refs name, in board order. A ref names ``(slot, note, id)``; a ref no READY,
    unclaimed row answers refuses ``invalid`` naming it."""

    def names(ref: RowRef, row: Any) -> bool:
        return row.ref == ref

    missing = [ref.id for ref in refs if not any(names(ref, row) for row in ready)]
    if missing:
        raise WorkRefused(Reason.INVALID, "not a READY, unclaimed row of this workspace: " + ", ".join(missing))
    return [row for row in ready if any(names(ref, row) for ref in refs)]


def _stamp(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


class BatchDispatcher:
    """The operations over one machine's view of every workspace's batches."""

    def __init__(
        self,
        *,
        source_for: Callable[[str], WorkSource],
        manifests: ManifestStore,
        executor: Executor,
        machine: Callable[[], str],
        roster: Callable[[str], list[Member]] = lambda _ws: [],
        slot_roles: Callable[[str], dict[str, str]] = lambda _ws: {},
        slot_gates: Callable[[str], Mapping[str, tuple[str, ...] | None]] = lambda _ws: {},
        budget_for: Callable[[str], Budget] = lambda _ws: Budget(),
        box_idle: Callable[[], bool] = idle_box,
        lander: Lander | None = None,
        workspaces: Callable[[], list[str]] = list,
        now: Callable[[], datetime] | None = None,
        turn_records: Callable[[], list[dict[str, Any]]] | None = None,
        price: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None,
    ) -> None:
        self._source_for = source_for
        self.manifests = manifests
        self.executor = executor
        self._machine = machine
        self._roster = roster
        self._slot_roles = slot_roles
        self._slot_gates = slot_gates
        self._budget_for = budget_for
        self._box_idle = box_idle
        self._lander = lander or UnbuiltLander()
        self._workspaces = workspaces
        self._now = now or (lambda: datetime.now(UTC))
        self._turn_records = turn_records or _all_turn_records
        self._price = price or _turn_audit_price

    # ── reads ────────────────────────────────────────────────────────────

    def plan(self, workspace_id: str, *, scheduled: bool = False,
             rows: tuple[RowRef, ...] | None = None) -> Plan:
        """The workspace's READY rows as lanes; with ``rows``, ONLY those refs (RT-BATCH-PLAN-ROWS) —
        a ref that is not a READY, unclaimed row of the workspace refuses ``invalid`` naming it."""

        if scheduled:
            automation_allows(self.automation(workspace_id), BatchAction.PLAN)
        source = self._source_for(workspace_id)
        ready = source.ready(workspace_id)
        rows = ready if rows is None else _chosen(ready, rows)
        planned = make_plan(rows, workspace_id=workspace_id, roster=self._roster(workspace_id),
                            slot_roles=self._slot_roles(workspace_id), budget=self._budget_for(workspace_id),
                            slot_gates=self._slot_gates(workspace_id), ended=self._ended(workspace_id))
        receipts.emit("batch.planned", workspace_id=workspace_id, batch_id=planned.id,
                      lanes=[lane.id for lane in planned.lanes], asks=list(planned.asks))
        return planned

    def _ended(self, workspace_id: str) -> set[str]:
        """The workspace's batch ids whose wave is over (ABORTED, LANDED): a re-plan of the same rows mints a
        fresh id instead of replaying one, so Start schedules again (COMP-WORK-RUN-AGAIN-REUSES-ABORTED-WAVE)."""

        return {key for key, text in self.manifests.texts(workspace_id).items()
                if (b := fold(text)) is not None and b.state in _ENDED}

    def automation(self, workspace_id: str) -> Automation:
        return automation_of(self.manifests.settings(workspace_id))

    def load(self, workspace_id: str, batch_id: str, *, fresh: bool = True) -> Batch:
        text = self.manifests.texts(workspace_id, fresh=fresh).get(batch_id)
        batch = fold(text) if text is not None else None
        if batch is None:
            raise WorkRefused(Reason.BATCH_MISSING, batch_id)
        return batch

    def reviewed_action(self, workspace_id, params, *, release):
        from agent_runtime.work.boards.batch.review import reviewed_action

        return reviewed_action(self, workspace_id, params, release=release)

    def status(self, workspace_id: str, batch_id: str | None = None, *,
               principal: str = "", install: str = "") -> dict[str, Any]:
        """Every batch of the workspace (or one), each lane's rows with their marks at the tip, and each
        lane's ``usage`` — its run's turn-record tokens priced now (RT-BATCH-LANE-WORKTREES-AND-USAGE)."""

        texts = self.manifests.texts(workspace_id)
        if batch_id is not None and batch_id not in texts:
            raise WorkRefused(Reason.BATCH_MISSING, batch_id)
        batches = [b for key, text in sorted(texts.items()) if batch_id in (None, key) and (b := fold(text))]
        rows = {row.ref: row for row in self._source_for(workspace_id).verified_rows(workspace_id)}
        marks = lambda ref: ("gone" if ref not in rows else
                             rows[ref].taken.who if rows[ref].taken else (rows[ref].status or Status.READY).value)
        runs = any(lane.run_id for b in batches for lane in (*b.lanes, b.landing))
        turns = self._turn_records() if runs else []
        index = usage_index(turns)
        turn_ids = {f"{r.get('root_chat_session_id')}/{r.get('client_message_id')}":
                    r.get("turn_id") or r.get("client_message_id") for r in turns}
        personas = {member.instance_id: member.persona_id for member in self._roster(workspace_id)} if runs else {}

        def batch_wire(b: Batch) -> dict[str, Any]:
            wire = b.wire()
            for lane_wire, lane in zip((*wire["lanes"], wire["landing"]), (*b.lanes, b.landing), strict=True):
                lane_wire["usage"] = lane_usage(lane.run_id, index, self._price)
                lane_wire["offers"] = {"stop": offer_wire(lane_refusal(lane))}
                # Manifest RUNNING means submitted, not executing. Only this
                # machine's executor can confirm the exact native attempt.
                lane_wire["execution"] = None
                lane_wire["session_id"] = None
                lane_wire["persona_id"] = personas.get(lane.persona)
                turn_id = turn_ids.get(lane.run_id)
                lane_wire["turn_work_id"] = f"chat_turn:{turn_id}" if turn_id else None
                if lane.run_id and b.owner_machine == self._machine():
                    try:
                        lane_wire["execution"] = self.executor.status(lane.run_id).value
                    except Exception:
                        logger.warning("batch execution unavailable: %s/%s", b.id, lane.id, exc_info=True)
                    if lane_wire["execution"] in {RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.SETTLED}:
                        root, separator, message = lane.run_id.partition("/")
                        if root and separator and message:
                            lane_wire["session_id"] = root
            executions = {ref: row_execution(b, lane, lane_wire["execution"])
                          for lane, lane_wire in zip(b.lanes, wire["lanes"], strict=True)
                          for ref in _held_rows(lane, claimed=lambda r: r in rows and rows[r].taken is not None)}
            from agent_runtime.work.boards.batch.review import review

            result = {**wire, "offers": {offer.value: offer_wire(self._refusal(b, offer)) for offer in BatchOffer},
                    "marks": {f"{r.slot}/{r.id}": marks(r) for lane in b.lanes
                                      for r in (lane.rows or lane.lane.rows)},
                    # MUTATION: answer every row "running" and test_the_status_names_each_claimed_rows_execution reddens.
                    "row_executions": {f"{r.slot}/{r.id}": fact for r, fact in executions.items()}}

            return review(b, result, rows, self._machine(), texts[b.id], principal, install)

        return {"automation": self.automation(workspace_id).value, "machine": self._machine(),
                "batches": [batch_wire(b) for b in batches]}

    # ── start ────────────────────────────────────────────────────────────

    def start(self, workspace_id: str, plan_id: str, *, personas: Mapping[str, str] | None = None,
              scheduled: bool = False, rows: tuple[RowRef, ...] | None = None) -> Batch:
        """``rows`` is the chosen set ``plan`` was given (RT-BATCH-PLAN-ROWS): start re-plans the same set
        so the plan id still detects a moved board."""

        if scheduled:
            automation_allows(self.automation(workspace_id), BatchAction.START)
        if plan_id not in self.manifests.texts(workspace_id):
            self._open(workspace_id, plan_id, personas or {}, rows)
        batch = self.load(workspace_id, plan_id)
        if (refused := owner_refusal(batch, self._machine())) is not None:
            raise refused
        for record in batch.lanes:
            if record.state is LaneState.PLANNED:
                self._claim(workspace_id, batch, record)
        receipts.emit("batch.started", workspace_id=workspace_id, batch_id=plan_id, scheduled=scheduled)
        return self.advance(workspace_id, plan_id)

    def _open(self, workspace_id: str, plan_id: str, personas: Mapping[str, str],
              rows: tuple[RowRef, ...] | None = None) -> None:
        planned = self.plan(workspace_id, rows=rows)
        if planned.id != plan_id:
            raise WorkRefused(Reason.CONFLICT, f"the board moved since {plan_id} was planned (now {planned.id})")
        planned = planned.with_personas(personas)
        if planned.asks:
            raise WorkRefused(Reason.PERSONA_UNRESOLVED, "name a persona instance for " + ", ".join(planned.asks))
        move(BATCH_MOVES, BatchState.PLANNED, BatchEvent.START)
        from agent_runtime.work.boards.work_store.persona_turn import render_brief

        files = {manifest_path(plan_id): head(planned, owner_machine=self._machine(), created_at=self._at())}
        for lane in (*planned.lanes, planned.landing):
            files[brief_path(plan_id, lane.id)] = render_brief(self._assignment(plan_id, lane.rows, lane.persona or "",
                                                                                lane, lane.id)) + "\n"
        line = entry_line(self._at(), BATCH_SUBJECT, BatchState.STARTED.value, {"plan": planned.wire()})
        self.manifests.append(workspace_id, plan_id, [line], f"{plan_id}:started", files=files)

    def _claim(self, workspace_id: str, batch: Batch, record: LaneRecord) -> None:
        source = self._source_for(workspace_id)
        who = Claimant.persona(record.persona or "")
        claimed: list[RowRef] = []
        lost: list[list[str]] = []
        for ref in record.lane.rows:
            try:
                source.claim(ref, who, f"{batch.id}:{record.id}:claim:{ref.id}")
                claimed.append(ref)
            except WorkRefused as refused:
                lost.append([ref.slot, ref.note, ref.id, refused.reason.value])
        lines = [self._lane_line(record.id, move(LANE_MOVES, record.state, LaneEvent.CLAIM), {
            "rows": [r.items() for r in claimed], "persona": record.persona, "lost": lost})]
        if not claimed:
            lines.append(self._lane_line(record.id, LaneState.STOPPED, {"reason": "no row could be claimed"}))
        self.manifests.append(workspace_id, batch.id, lines, f"{batch.id}:{record.id}:claimed")

    # ── running lanes ────────────────────────────────────────────────────

    def advance(self, workspace_id: str, batch_id: str) -> Batch:
        """Start what the budget allows; mark ``READY_TO_LAND`` once every lane settled with work."""

        batch = self.load(workspace_id, batch_id)
        if batch.owner_machine != self._machine():
            return batch
        if batch.state is BatchState.LANDING and batch.landing.state is LaneState.CLAIMED:
            self._run(workspace_id, batch, batch.landing)
            return self.load(workspace_id, batch_id)
        if batch.state is not BatchState.STARTED:
            return batch
        quiet = any(r.lane.quiet_box and r.state is LaneState.CLAIMED for r in batch.lanes)
        start, waiting = startable(batch, batch.budget, box_idle=self._box_idle() if quiet else True)
        for record in waiting:
            receipts.emit("batch.waiting_box", workspace_id=workspace_id, batch_id=batch_id, lane=record.id)
        for record in start:
            self._run(workspace_id, batch, record)
        batch = self.load(workspace_id, batch_id) if start else batch
        if ready_to_land(batch.lanes):
            state = move(BATCH_MOVES, batch.state, BatchEvent.LANES_SETTLED)
            self.manifests.append(workspace_id, batch_id, [self._batch_line(state, {})], f"{batch_id}:ready_to_land")
            receipts.emit("batch.ready_to_land", workspace_id=workspace_id, batch_id=batch_id)
            batch = self.load(workspace_id, batch_id)
        elif nothing_to_land(batch.lanes):
            state = move(BATCH_MOVES, batch.state, BatchEvent.NOTHING_TO_LAND)
            line = self._batch_line(state, {"reason": NOTHING_TO_LAND_REASON, "disposition": "nothing_to_land"})
            self.manifests.append(workspace_id, batch_id, [line], f"{batch_id}:aborted")
            receipts.emit("batch.aborted", workspace_id=workspace_id, batch_id=batch_id, reason=NOTHING_TO_LAND_REASON)
            batch = self.load(workspace_id, batch_id)
        return batch

    def _assignment(self, batch_id: str, rows: tuple[RowRef, ...], persona: str, lane: Any, request: str) -> Assignment:
        return Assignment(rows, persona, lane.brief, f"{batch_id}:{request}", heavy=lane.heavy,
                          skills=lane.skills)

    def _request(self, batch: Batch, record: LaneRecord) -> str:
        return f"{LANDING_ID}:{batch.landing_attempt}" if record.lane.kind is LaneKind.LANDING else record.id

    def _run(self, workspace_id: str, batch: Batch, record: LaneRecord) -> None:
        a = self._assignment(batch.id, record.rows, record.persona or "", record.lane, self._request(batch, record))
        refusal = self.executor.can_start(a)
        try:
            if refusal is not None:
                raise WorkRefused(refusal, a.persona_instance_id)
            run = self.executor.start(a)
        except WorkRefused as refused:
            receipts.emit("batch.lane_refused", workspace_id=workspace_id, batch_id=batch.id, lane=record.id,
                          reason=refused.reason.value, detail=refused.detail)
            return
        data: dict[str, Any] = {"run_id": run.run_id}
        if getattr(run, "worktrees", ()):
            data["worktrees"] = list(run.worktrees)  # RT-BATCH-LANE-WORKTREES-AND-USAGE: "running" is readable
        line = self._lane_line(record.id, move(LANE_MOVES, record.state, LaneEvent.RUN), data)
        self.manifests.append(workspace_id, batch.id, [line], f"{a.request_id}:running")

    def settled(self, run: Run, outcome: Outcome) -> None:
        """The executor's settle callback: a batch lane's turn ended (any other run is not ours)."""

        batch_id, _sep, request = run.request_id.partition(":")
        if not batch_id.startswith("BATCH-") or not request:
            return
        found = find_batch(self.manifests, self._workspaces(), batch_id)
        if found is None:
            logger.warning("batch %s settled a run but no manifest names it", batch_id)
            return
        workspace_id, batch = found
        record = batch.lane(request.split(":")[0])
        if record.state is not LaneState.RUNNING or record.run_id not in ("", run.run_id):
            return  # a repeat settle, or a run this lane no longer waits on
        settle = self._landing_settled if record.lane.kind is LaneKind.LANDING else self._lane_settled
        settle(workspace_id, batch, record, outcome)
        self.advance(workspace_id, batch_id)

    def _lane_settled(self, workspace_id: str, batch: Batch, record: LaneRecord, outcome: Outcome) -> None:
        source = self._source_for(workspace_id)
        who = Claimant.persona(record.persona or "")
        stopping = record.stop_requested or batch.state is BatchState.ABORTED
        done, errors = 0, []
        for ref in record.rows:
            ending = outcome.per_row.get(ref) or RowEnding(outcome.verdict, reason="the lane named no ending")
            ending = replace(ending, commit=outcome.completion_commit)
            if stopping and ending.verdict is not Verdict.DONE:
                ending = RowEnding(Verdict.STOPPED, reason=OPERATOR_STOP_REASON)
            try:
                ROW_ENDINGS[ending.verdict](source, ref, who, ending)
                done += ending.verdict is Verdict.DONE
            except WorkRefused as refused:
                errors.append([ref.id, refused.reason.value])
        event = LaneEvent.REPORT if outcome.verdict in _REPORTED and not stopping else LaneEvent.STOP
        state = move(LANE_MOVES, record.state, event)
        line = self._lane_line(record.id, state, {"verdict": outcome.verdict.value, "tool_calls": outcome.tool_calls,
                                                  "commits": list(outcome.commits), "done_rows": done,
                                                  "errors": errors})
        self.manifests.append(workspace_id, batch.id, [line], f"{batch.id}:{record.id}:settled")
        receipts.emit("batch.lane_settled", workspace_id=workspace_id, batch_id=batch.id, lane=record.id,
                      state=state.value, verdict=outcome.verdict.value, done_rows=done, errors=errors)

    def _landing_settled(self, workspace_id: str, batch: Batch, record: LaneRecord, outcome: Outcome) -> None:
        """The landing turn and its code-run gate ended: the GATE decides green; the persona's verdict is advisory."""

        green = batch.state is BatchState.LANDING and is_green(outcome.gates, slots_of(batch))
        lane_state = move(LANE_MOVES, record.state, LaneEvent.REPORT if green else LaneEvent.STOP)
        lines = [self._lane_line(record.id, lane_state, {"verdict": outcome.verdict.value,
                                                         "tool_calls": outcome.tool_calls,
                                                         "commits": list(outcome.commits)})]
        if batch.state is BatchState.LANDING:
            state = move(BATCH_MOVES, batch.state, BatchEvent.LANDING_GREEN if green else BatchEvent.LANDING_RED)
            gate = "; ".join(f"{g.slot}: exit {g.exit_code} — {g.summary}" for g in outcome.gates) or "no gate ran"
            lines.append(self._batch_line(state, {"gate": gate, "gate_receipts": [g.wire() for g in outcome.gates],
                                                  "advisory": outcome.report[-_GATE_TAIL:]}))
            receipts.emit("batch.awaiting_approval" if green else "batch.landing_red", workspace_id=workspace_id,
                          batch_id=batch.id, attempt=batch.landing_attempt, advisory_verdict=outcome.verdict.value,
                          gates=[g.wire() for g in outcome.gates])
        self.manifests.append(workspace_id, batch.id, lines, f"{batch.id}:{self._request(batch, record)}:settled")

    # ── stop ─────────────────────────────────────────────────────────────

    def stop(self, workspace_id: str, batch_id: str, lane_id: str | None = None) -> Batch:
        """Stop one lane, or (no lane) abort the batch: every claim released, running turns waited on."""

        batch = self.load(workspace_id, batch_id)
        if lane_id is not None:
            record = batch.lane(lane_id)
            # MUTATION: drop this check and test_each_verb_refuses_exactly_what_status_does_not_offer reddens
            # (a second stop of a lane whose stop is asked runs again).
            if (refused := lane_refusal(record)) is not None:
                raise refused
            self._stop_lane(workspace_id, batch, record)
            return self.advance(workspace_id, batch_id)  # the last lane's stop settles the batch
        self._offered(batch, BatchOffer.ABORT)
        if batch.lanes and all(lane.state is LaneState.STOPPED for lane in batch.lanes):
            snapshot = self.status(workspace_id, batch_id)["batches"][0]
            if snapshot["offers"]["release"]["offered"]:
                raise WorkRefused(Reason.STATE_TRANSITION_INVALID)
        state = move(BATCH_MOVES, batch.state, BatchEvent.ABORT)
        for record in (*batch.lanes, batch.landing):
            if record.state not in _SETTLED and not (record.lane.kind is LaneKind.LANDING
                                                     and record.state is LaneState.PLANNED):
                self._stop_lane(workspace_id, batch, record)
        self.manifests.append(workspace_id, batch_id, [self._batch_line(state, {"reason": "operator stop"})],
                              f"{batch_id}:aborted")
        receipts.emit("batch.aborted", workspace_id=workspace_id, batch_id=batch_id)
        return self.load(workspace_id, batch_id)

    def _stop_lane(self, workspace_id: str, batch: Batch, record: LaneRecord) -> None:
        if record.state is LaneState.RUNNING:
            mine = batch.owner_machine == self._machine()
            stopped = mine and bool(self.executor.stop(record.run_id, StopReason.OPERATOR).get("stopped"))
            if not stopped:
                if not record.stop_requested:
                    line = self._lane_line(record.id, STOP_REQUESTED, {})
                    self.manifests.append(workspace_id, batch.id, [line], f"{batch.id}:{record.id}:stop_requested")
                receipts.emit("batch.stop_requested", workspace_id=workspace_id, batch_id=batch.id, lane=record.id)
                return
        state = move(LANE_MOVES, record.state, LaneEvent.STOP)
        source = self._source_for(workspace_id)
        who = Claimant.persona(record.persona or "")
        ending = RowEnding(Verdict.STOPPED, reason=OPERATOR_STOP_REASON)
        for ref in record.rows:
            try:
                ROW_ENDINGS[Verdict.STOPPED](source, ref, who, ending)
            except WorkRefused as refused:
                logger.warning("batch %s lane %s: release of %s refused %s", batch.id, record.id, ref.id,
                               refused.reason.value)
        line = self._lane_line(record.id, state, {"verdict": Verdict.STOPPED.value})
        self.manifests.append(workspace_id, batch.id, [line], f"{batch.id}:{self._request(batch, record)}:stopped")

    # ── land and approve: the operator's alone ───────────────────────────

    def land(self, workspace_id: str, batch_id: str, *, persona: str | None = None) -> Batch:
        with _one_landing(batch_id):
            return self._land(workspace_id, batch_id, persona)

    def _land(self, workspace_id: str, batch_id: str, persona: str | None) -> Batch:
        batch = self.load(workspace_id, batch_id)
        self._offered(batch, BatchOffer.LAND)
        state = move(BATCH_MOVES, batch.state, BatchEvent.LAND)
        who = persona or batch.landing.persona
        if not who:
            raise WorkRefused(Reason.PERSONA_UNRESOLVED, f"name a persona instance for {LANDING_ID}")
        attempt = batch.landing_attempt + 1
        lines = [self._batch_line(state, {"persona": who, "attempt": attempt}),
                 self._lane_line(LANDING_ID, LaneState.CLAIMED, {"rows": [], "persona": who})]
        self.manifests.append(workspace_id, batch_id, lines, f"{batch_id}:land:{attempt}")
        receipts.emit("batch.landing", workspace_id=workspace_id, batch_id=batch_id, attempt=attempt)
        return self.advance(workspace_id, batch_id)

    def approve(self, workspace_id: str, batch_id: str) -> Batch:
        batch = self.load(workspace_id, batch_id)
        self._offered(batch, BatchOffer.APPROVE)
        state = move(BATCH_MOVES, batch.state, BatchEvent.APPROVE)
        with _one_landing(batch_id):
            try:
                sha = self._lander.push(batch)
            except WorkRefused as refused:
                if refused.reason is Reason.PUSH_CONTENDED:
                    self._approve_contended(workspace_id, batch, refused)
                raise
        self.manifests.append(workspace_id, batch_id, [self._batch_line(state, {"landing_sha": sha})],
                              f"{batch_id}:landed")
        receipts.emit("batch.landed", workspace_id=workspace_id, batch_id=batch_id, landing_sha=sha)
        return self.load(workspace_id, batch_id)

    def _approve_contended(self, workspace_id: str, batch: Batch, refused: WorkRefused) -> None:
        """The default branch moved under an AWAITING_APPROVAL batch: no Approve can pass until it lands again,
        so it goes back to READY_TO_LAND and stops holding the machine's one landing slot; the refusal still
        reaches the caller (RT-WORK-STALE-APPROVAL-HOLDS-LANDING)."""

        state = move(BATCH_MOVES, batch.state, BatchEvent.APPROVE_CONTENDED)
        line = self._batch_line(state, {"reason": refused.reason.value, "detail": str(refused.detail or "")})
        self.manifests.append(workspace_id, batch.id, [line], f"{batch.id}:approve_contended:{batch.landing_attempt}")
        receipts.emit("batch.approve_contended", workspace_id=workspace_id, batch_id=batch.id,
                      attempt=batch.landing_attempt)

    # ── the tick and the lookups ─────────────────────────────────────────

    def tick(self) -> None:
        """Advance every batch this machine owns (lanes waiting on the budget, the box or a refusal)."""

        for workspace_id in self._workspaces():
            try:
                for batch_id, text in self.manifests.texts(workspace_id, fresh=False).items():
                    batch = fold(text)
                    if batch is not None and batch.owner_machine == self._machine() and batch.state in (
                            BatchState.STARTED, BatchState.LANDING):
                        self.advance(workspace_id, batch_id)
            except Exception:
                logger.warning("batch tick could not advance workspace %s", workspace_id, exc_info=True)

    def _landing_elsewhere(self, batch_id: str) -> str | None:
        """Another batch this machine is landing, in any workspace (one landing at a time, plan §3.3)."""

        for workspace_id in self._workspaces():
            for key, text in self.manifests.texts(workspace_id, fresh=False).items():
                other = fold(text) if key != batch_id else None
                if other is not None and other.owner_machine == self._machine() and other.state in _HOLDING_LANDING:
                    return key
        return None

    def _refusal(self, batch: Batch, offer: BatchOffer) -> WorkRefused | None:
        """``machine.batch_refusal`` with this dispatcher's machine, landing slot and gate: what the verb
        answers and what ``status`` shows as ``offers``."""

        def landing_elsewhere() -> WorkRefused | None:
            busy = self._landing_elsewhere(batch.id)
            return None if busy is None else WorkRefused(Reason.LANDING_IN_PROGRESS, busy)

        def gate() -> WorkRefused | None:
            try:
                require_green(batch.gate_receipts, slots_of(batch))
            except WorkRefused as refused:
                return refused
            return None

        return batch_refusal(batch, offer, machine=self._machine(), landing_elsewhere=landing_elsewhere, gate=gate)

    def _offered(self, batch: Batch, offer: BatchOffer) -> None:
        # MUTATION: return early here and test_each_verb_refuses_exactly_what_status_does_not_offer reddens.
        if (refused := self._refusal(batch, offer)) is not None:
            raise refused

    def _at(self) -> str:
        return _stamp(self._now())

    def _lane_line(self, lane_id: str, state: LaneState | str, data: Mapping[str, Any]) -> str:
        return entry_line(self._at(), LANE_PREFIX + lane_id, getattr(state, "value", state), data)

    def _batch_line(self, state: BatchState, data: Mapping[str, Any]) -> str:
        return entry_line(self._at(), BATCH_SUBJECT, state.value, data)


# ── the serve's defaults ───────────────────────────────────────────────────


def _workspace_roster(workspace_id: str) -> list[Member]:
    from agent_runtime.agents import PersonaInstanceStore

    # The workspace's own instances only: an instance of another workspace is never borrowed, and one
    # standing in no workspace is no member of any (the runtime-global hidden copies the operator's
    # free-floating chats ran on are gone: RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT).
    # MUTATION: admit ``workspace_id is None`` again and test_a_batch_roster_borrows_no_unplaced_instance reddens.
    found = sorted((i for i in PersonaInstanceStore().list_all() if i.workspace_id == workspace_id), key=lambda i: i.id)
    return [Member(i.id, i.persona_id, i.role) for i in found]


def _slot_roles(workspace_id: str) -> dict[str, str]:
    from agent_runtime.workspaces import visible_slots

    roles: dict[str, str] = {}
    for seen in visible_slots(workspace_id).values():  # the boards key by bare slot name; the first owner wins
        roles.setdefault(seen.name, str((seen.record.get("context") or {}).get("role") or ""))
    return roles


def _slot_gates(workspace_id: str) -> dict[str, tuple[str, ...] | None]:
    """Each board's landing gate (``gate.slot_gate``): declared, by toolchain kind, the default brain's no-op, or None."""

    from agent_runtime.work.boards.work_store.board import workspace_boards
    from agent_runtime.workspaces import resolve_slot

    def declared(board) -> dict | None:
        resolved = resolve_slot(workspace_id, board.slot)
        return resolved.declaration if resolved else None

    return {board.slot: slot_gate(declared(board), is_default=board.is_default) for board in workspace_boards(workspace_id)}


def _budget(workspace_id: str) -> Budget:
    from agent_runtime.work.boards.work_store.engine import default_cap

    return Budget(max_lanes=default_cap(workspace_id))


def _workspace_ids() -> list[str]:
    from agent_runtime.work.boards.service import workspace_ids

    return workspace_ids()


def default_dispatcher(*, persona: Any = None, executor: Executor | None = None,
                       lander: Lander | None = None) -> BatchDispatcher:
    """The serve's dispatcher: the boards, the default brain's manifests, lanes in worktrees (B5).

    ``persona`` is the serve's ``PersonaTurnExecutor`` (its settles carry every lane's turn); the lane
    executor wraps it and the dispatcher hears the lane executor's settles, commits included.
    """

    from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor
    from agent_runtime.work.boards.batch.board_source import BoardSource
    from agent_runtime.work.boards.batch.lander import GitLander
    from agent_runtime.work.boards.batch.lane_executor import BatchLaneExecutor
    from agent_runtime.work.boards.batch.manifest import BrainManifestStore

    manifests = BrainManifestStore()
    executor = executor or BatchLaneExecutor(inner=persona or PersonaTurnExecutor(), manifests=manifests,
                                             workspaces=_workspace_ids)
    built = BatchDispatcher(source_for=BoardSource, manifests=manifests, executor=executor, machine=this_machine,
                            roster=_workspace_roster, slot_roles=_slot_roles, slot_gates=_slot_gates,
                            budget_for=_budget, lander=lander or GitLander(), workspaces=_workspace_ids)
    executor.on_settle(built.settled)
    return built
