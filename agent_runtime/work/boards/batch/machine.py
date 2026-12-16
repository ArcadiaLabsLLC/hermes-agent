"""The batch → lane → landing state machine (dispatcher plan §3.2, §3.3), as tables. Pure.

``BATCH_MOVES`` and ``LANE_MOVES`` are the only transitions; any other is ``state_transition_invalid``.
``LANDED`` is reachable from ``AWAITING_APPROVAL`` alone, by ``APPROVE`` — the owner's push to ``main`` —
and nothing automates ``LAND`` or ``APPROVE`` (``AUTOMATABLE``; owner ruling 2026-10-18).

The tree, where it differs from the plan's table: a lane is ``PLANNED`` between the manifest's
``STARTED`` line and its rows' claims (a start that crashed half way resumes there); a landing lane
that does not report green moves the batch back to ``READY_TO_LAND`` (``LANDING_RED``), so the
operator can land again — the plan's table names no red edge. A started batch whose every lane settled
with nothing to land (every lane stopped, or reported no commit and no done row) ends ``ABORTED`` by
itself (``NOTHING_TO_LAND``, RT-BATCH-SETTLE-WHEN-EVERY-LANE-STOPPED) instead of staying ``STARTED``.

``batch_refusal`` / ``lane_refusal`` are the operator verbs' one check: ``land``, ``approve``, ``abort`` and a
lane's ``stop`` refuse with what they return, and ``runtime.batch.status`` shows the same answer as ``offers``,
so a client offers exactly what the verbs allow and keeps no copy of these tables
(RT-FU-A-WAVES-STATUS-READ-NAMES-THE-MOVES-EACH-BATCH-AND-LANE-OFFERS-NOW).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, TypeVar

from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.models import GateReceipt, Verdict
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.batch.planner import Budget, Lane, LaneKind

__layer__ = "policy"
__all__ = [
    "AUTOMATABLE",
    "BATCH_MOVES",
    "LANE_MOVES",
    "LIVE",
    "Automation",
    "Batch",
    "BatchAction",
    "BatchEvent",
    "BatchOffer",
    "BatchState",
    "LaneEvent",
    "LaneRecord",
    "LaneState",
    "automation_allows",
    "batch_refusal",
    "lane_refusal",
    "move",
    "nothing_to_land",
    "offer_wire",
    "owner_refusal",
    "ready_to_land",
    "startable",
]


class BatchState(StrEnum):
    PLANNED = "PLANNED"
    STARTED = "STARTED"
    READY_TO_LAND = "READY_TO_LAND"
    LANDING = "LANDING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    LANDED = "LANDED"
    ABORTED = "ABORTED"


class BatchEvent(StrEnum):
    START = "start"
    LANES_SETTLED = "lanes_settled"
    NOTHING_TO_LAND = "nothing_to_land"
    LAND = "land"
    LANDING_GREEN = "landing_green"
    LANDING_RED = "landing_red"
    APPROVE = "approve"
    #: Approve refused because the default branch moved: back to READY_TO_LAND, freeing the machine's one
    #: landing slot, so the operator lands again (RT-WORK-STALE-APPROVAL-HOLDS-LANDING).
    APPROVE_CONTENDED = "approve_contended"
    ABORT = "abort"


class LaneState(StrEnum):
    PLANNED = "PLANNED"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    REPORTED = "REPORTED"
    STOPPED = "STOPPED"


class LaneEvent(StrEnum):
    CLAIM = "claim"
    RUN = "run"
    REPORT = "report"
    STOP = "stop"


_ABORTABLE = (BatchState.STARTED, BatchState.READY_TO_LAND, BatchState.LANDING, BatchState.AWAITING_APPROVAL)

BATCH_MOVES: dict[tuple[BatchState, BatchEvent], BatchState] = {
    (BatchState.PLANNED, BatchEvent.START): BatchState.STARTED,
    (BatchState.STARTED, BatchEvent.LANES_SETTLED): BatchState.READY_TO_LAND,
    (BatchState.STARTED, BatchEvent.NOTHING_TO_LAND): BatchState.ABORTED,
    (BatchState.READY_TO_LAND, BatchEvent.LAND): BatchState.LANDING,
    (BatchState.LANDING, BatchEvent.LANDING_GREEN): BatchState.AWAITING_APPROVAL,
    (BatchState.LANDING, BatchEvent.LANDING_RED): BatchState.READY_TO_LAND,
    (BatchState.AWAITING_APPROVAL, BatchEvent.APPROVE): BatchState.LANDED,
    (BatchState.AWAITING_APPROVAL, BatchEvent.APPROVE_CONTENDED): BatchState.READY_TO_LAND,
    **{(state, BatchEvent.ABORT): BatchState.ABORTED for state in _ABORTABLE},
}

LANE_MOVES: dict[tuple[LaneState, LaneEvent], LaneState] = {
    (LaneState.PLANNED, LaneEvent.CLAIM): LaneState.CLAIMED,
    (LaneState.PLANNED, LaneEvent.STOP): LaneState.STOPPED,
    (LaneState.CLAIMED, LaneEvent.RUN): LaneState.RUNNING,
    (LaneState.CLAIMED, LaneEvent.STOP): LaneState.STOPPED,
    (LaneState.RUNNING, LaneEvent.REPORT): LaneState.REPORTED,
    (LaneState.RUNNING, LaneEvent.STOP): LaneState.STOPPED,
}

#: A batch in one of these still holds (or may hold) claims and runs lanes.
LIVE = frozenset({BatchState.STARTED, BatchState.READY_TO_LAND, BatchState.LANDING, BatchState.AWAITING_APPROVAL})
_SETTLED = frozenset({LaneState.REPORTED, LaneState.STOPPED})

S = TypeVar("S", BatchState, LaneState)


def move(table: Mapping[tuple[S, Any], S], state: S, event: StrEnum) -> S:
    """The state ``event`` moves ``state`` to, or ``state_transition_invalid``."""

    nxt = table.get((state, event))
    if nxt is None:
        raise WorkRefused(Reason.STATE_TRANSITION_INVALID, f"{state.value} --{event.value}-->")
    return nxt


def _refused_edge(table: Mapping[tuple[S, Any], S], state: S, event: StrEnum) -> WorkRefused | None:
    try:
        move(table, state, event)
    except WorkRefused as refused:
        return refused
    return None


# ── automation (plan §3.3) ─────────────────────────────────────────────────


class Automation(StrEnum):
    OFF = "off"
    PLAN = "plan"
    START = "start"


class BatchAction(StrEnum):
    """The operator's manual points (plan §3.3); ``LAND`` and ``APPROVE`` are never automated."""

    PLAN = "plan"
    START = "start"
    STOP = "stop"
    LAND = "land"
    APPROVE = "approve"
    #: Approve refused because the default branch moved: back to READY_TO_LAND, freeing the machine's one
    #: landing slot, so the operator lands again (RT-WORK-STALE-APPROVAL-HOLDS-LANDING).
    APPROVE_CONTENDED = "approve_contended"


#: What a scheduler fire may do at each ``batch_automation`` level; land and approve appear at none.
AUTOMATABLE: dict[Automation, frozenset[BatchAction]] = {
    Automation.OFF: frozenset(),
    Automation.PLAN: frozenset({BatchAction.PLAN}),
    Automation.START: frozenset({BatchAction.PLAN, BatchAction.START}),
}


def automation_allows(level: Automation, action: BatchAction) -> None:
    """Refuse ``automation_off`` unless the workspace's level lets a scheduler fire do ``action``."""

    if action not in AUTOMATABLE[level]:
        raise WorkRefused(Reason.AUTOMATION_OFF, f"batch_automation={level.value} does not automate {action.value}")


# ── the folded batch ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class LaneRecord:
    """A lane as its manifest lines fold: the planned lane plus where it is now."""

    lane: Lane
    state: LaneState = LaneState.PLANNED
    persona: str | None = None
    rows: tuple[RowRef, ...] = ()
    run_id: str = ""
    stop_requested: bool = False
    verdict: Verdict | None = None
    tool_calls: int | None = None
    commits: tuple[str, ...] = ()
    done_rows: int = 0
    #: The lane's worktrees (absolute paths), from its RUNNING line (RT-BATCH-LANE-WORKTREES-AND-USAGE).
    worktrees: tuple[str, ...] = ()
    #: ``(state, utc)`` per lane state its lines reached, the latest line's ``at`` for each; read as :attr:`at`.
    times: tuple[tuple[str, str], ...] = ()

    @property
    def id(self) -> str:
        return self.lane.id

    @property
    def at(self) -> dict[str, str]:
        """``{state: utc}`` — when the lane's lines reached each state."""
        return dict(self.times)

    def wire(self) -> dict[str, Any]:
        """``rows`` is what the lane CLAIMED (empty until its CLAIMED line); ``planned_rows`` is the plan's exact
        refs while the lane is still ``PLANNED`` (empty after), so a Stop of a started wave can review the whole
        scope before any claim (RT-BATCH-PLANNED-STOP-SCOPE)."""
        at = self.at
        planned = self.lane.rows if self.state is LaneState.PLANNED else ()
        return {"id": self.id, "kind": self.lane.kind.value, "state": self.state.value, "persona": self.persona,
                "rows": [r.items() for r in self.rows], "planned_rows": [r.items() for r in planned],
                "run_id": self.run_id or None,
                "stop_requested": self.stop_requested, "verdict": self.verdict.value if self.verdict else None,
                "tool_calls": self.tool_calls, "commits": list(self.commits), "done_rows": self.done_rows,
                "worktrees": list(self.worktrees), "claimed_at": at.get(LaneState.CLAIMED.value),
                "running_at": at.get(LaneState.RUNNING.value),
                "settled_at": at.get(self.state.value) if self.state in _SETTLED else None,
                "heavy": self.lane.heavy, "quiet_box": self.lane.quiet_box, "after": list(self.lane.after),
                "effort": self.lane.effort,
                "domain": None if self.lane.domain is None else [
                    self.lane.domain.slot, self.lane.domain.note, self.lane.domain.heading]}


@dataclass(frozen=True)
class Batch:
    id: str
    workspace_id: str
    owner_machine: str
    state: BatchState
    lanes: tuple[LaneRecord, ...]
    landing: LaneRecord
    budget: Budget
    landing_attempt: int = 0
    gate: str = ""
    landing_sha: str = ""
    #: The current landing attempt's code-run gate, one receipt per slot (``gate.GateRunner``).
    gate_receipts: tuple[GateReceipt, ...] = ()
    disposition: str | None = None
    release_key: str = ""

    def lane(self, lane_id: str) -> LaneRecord:
        found = next((lane for lane in (*self.lanes, self.landing) if lane.id == lane_id), None)
        if found is None:
            raise WorkRefused(Reason.BATCH_MISSING, f"{self.id} has no lane {lane_id}")
        return found

    def with_lane(self, record: LaneRecord) -> Batch:
        if record.lane.kind is LaneKind.LANDING:
            return replace(self, landing=record)
        return replace(self, lanes=tuple(record if lane.id == record.id else lane for lane in self.lanes))

    def wire(self) -> dict[str, Any]:
        return {"id": self.id, "workspace_id": self.workspace_id, "owner_machine": self.owner_machine,
                "state": self.state.value, "lanes": [lane.wire() for lane in self.lanes],
                "landing": self.landing.wire(), "budget": self.budget.wire(),
                "landing_attempt": self.landing_attempt, "gate": self.gate, "landing_sha": self.landing_sha or None,
                "gate_receipts": [g.wire() for g in self.gate_receipts]}


# ── the rules ──────────────────────────────────────────────────────────────


def startable(batch: Batch, budget: Budget, *, box_idle: bool) -> tuple[list[LaneRecord], list[LaneRecord]]:
    """(lanes to start now, quiet-box lanes waiting for an idle box) under the budget (plan §3.3).

    A lane starts when it is ``CLAIMED``, every lane it is ``after`` has settled, a slot is free
    (``max_lanes``), and its weight allows: a heavy lane only when no heavy lane and no landing runs,
    a light lane only under ``light_at_once``.
    """

    running = [lane for lane in batch.lanes if lane.state is LaneState.RUNNING]
    landing_runs = batch.landing.state is LaneState.RUNNING
    settled = {lane.id for lane in batch.lanes if lane.state in _SETTLED}
    start: list[LaneRecord] = []
    waiting: list[LaneRecord] = []
    for lane in batch.lanes:
        if lane.state is not LaneState.CLAIMED or not set(lane.lane.after) <= settled:
            continue
        live = running + start
        if len(live) >= budget.max_lanes:
            break
        heavy_now = sum(1 for other in live if other.lane.heavy)
        if lane.lane.heavy and (heavy_now >= budget.heavy_at_once or landing_runs):
            continue
        if not lane.lane.heavy and len(live) - heavy_now >= budget.light_at_once:
            continue
        if lane.lane.quiet_box and not box_idle:
            waiting.append(lane)
            continue
        start.append(lane)
    return start, waiting


def _has_work(lane: LaneRecord) -> bool:
    return bool(lane.commits) or lane.done_rows > 0


def ready_to_land(lanes: Sequence[LaneRecord]) -> bool:
    """Every lane settled and at least one carries work (plan §3.2 ``READY_TO_LAND``)."""

    return bool(lanes) and all(lane.state in _SETTLED for lane in lanes) and any(map(_has_work, lanes))


def nothing_to_land(lanes: Sequence[LaneRecord]) -> bool:
    """Every lane settled and none carries work: the batch can never land, so it ends (``NOTHING_TO_LAND``)."""

    return bool(lanes) and all(lane.state in _SETTLED for lane in lanes) and not any(map(_has_work, lanes))


# ── what the operator's verbs offer now ────────────────────────────────────


class BatchOffer(StrEnum):
    """The operator's batch verbs a client draws: ``abort`` is ``stop`` with no lane."""

    LAND = "land"
    APPROVE = "approve"
    ABORT = "abort"


_OFFER_EVENTS = {BatchOffer.LAND: BatchEvent.LAND, BatchOffer.APPROVE: BatchEvent.APPROVE,
                 BatchOffer.ABORT: BatchEvent.ABORT}

_Check = Callable[[], WorkRefused | None]


def batch_refusal(batch: Batch, offer: BatchOffer, *, machine: str, landing_elsewhere: _Check,
                  gate: _Check) -> WorkRefused | None:
    """Why ``offer`` is refused on ``batch`` now, or ``None`` when the verb would run.

    Checked in the verb's order, first refusal wins: ``land`` and ``approve`` need this machine to own the
    batch (``not_owner_machine``), then the ``BATCH_MOVES`` edge (``state_transition_invalid``), then ``land``
    no other landing on this machine (``landing_elsewhere``: ``landing_in_progress``) and ``approve`` a green
    receipt per slot (``gate``: ``gate_not_green``); ``abort`` needs only its edge, from any machine. The two
    callables are the dispatcher's own checks, run only when the earlier ones passed.
    """

    def owned() -> WorkRefused | None:
        return owner_refusal(batch, machine)

    def edge() -> WorkRefused | None:
        return _refused_edge(BATCH_MOVES, batch.state, _OFFER_EVENTS[offer])

    chains: dict[BatchOffer, tuple[_Check, ...]] = {
        BatchOffer.LAND: (owned, edge, landing_elsewhere),
        BatchOffer.APPROVE: (owned, edge, gate),
        BatchOffer.ABORT: (edge,),
    }
    return next((refused for check in chains[offer] if (refused := check()) is not None), None)


def owner_refusal(batch: Batch, machine: str) -> WorkRefused | None:
    """``not_owner_machine`` unless ``machine`` started ``batch``: only it runs lanes, lands or approves (§3.5)."""

    if batch.owner_machine == machine:
        return None
    return WorkRefused(Reason.NOT_OWNER_MACHINE, f"{batch.id} is owned by {batch.owner_machine}")


def lane_refusal(record: LaneRecord) -> WorkRefused | None:
    """Why a ``stop`` of this lane is refused now: no ``LANE_MOVES`` stop edge, or a stop already asked (the
    running turn's settle will end it; a second ask would change nothing)."""

    if record.stop_requested:
        return WorkRefused(Reason.STATE_TRANSITION_INVALID, f"{record.id}: a stop is already asked")
    return _refused_edge(LANE_MOVES, record.state, LaneEvent.STOP)


def offer_wire(refused: WorkRefused | None) -> dict[str, Any]:
    """``{offered, reason, detail}``: the verb runs now, or the typed refusal it would answer."""

    if refused is None:
        return {"offered": True, "reason": None, "detail": None}
    return {"offered": False, "reason": refused.reason.value, "detail": refused.detail or None}
