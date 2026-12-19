"""The Work engine — hands each persona-claimed row to its executor, writes the ending back (W3).

Work plan ``work-on-markdown-2026-10-18.md`` §6.3 and §8. The engine runs in the serve only (one writer
per machine) and never claims on its own: a row ``**TAKEN <date> persona:<instance_id>**`` (claimed through
``runtime.work.claim`` or ``start`` with an assignee) becomes ONE ``Assignment`` of that row; a row
taken by a session lane (``<who>`` not ``persona:…``) is never touched.

Every run is a ``RunRecord`` file under ``work_runs_dir(ws)``; the engine's whole state is
rebuilt from those files, so a restart loses nothing. A record moves
``starting → running → settled → closed``: ``starting`` is written BEFORE the executor's ``start``
(whose ``request_id`` makes it idempotent), so a crash between them retries the same run instead of
starting a second one; ``settled`` holds the outcome until the write-back lands; ``closed`` is reaped.

A scheduled ``RunAssignment`` fire comes in through ``WorkEngine.adopt``: the one place the engine
claims, for the row an operator armed, so that run is recorded and written back like any other. A
scheduled ``RunTask`` fire comes in through ``WorkEngine.adopt_task``, which builds the assignment from
the row as it reads at that fire; a run of a REPEATING schedule (``RunRecord.repeats``) that ends DONE
releases the row instead of archiving it, so the task is open and unclaimed for the next fire
(``RT-SCHEDULE-RUN-TASK-REPEATS``).

``tick`` runs three phases, in order: (1) settle what ended without reporting — a run that ended while
the serve was down (seen at construction, before the runner's first pass) or whose settle never
reached ``on_settle`` within a tick is ``FAILED`` — and retry owed write-backs; (2) start a run for
each persona-claimed row with no live record, under the workspace's lane cap; (3) reap closed records.

The write-back is the ``WRITE_BACKS`` table, one ``RowOp`` per step through the W2 writer, keyed by
row ID, each with a request id derived from the run's (``<run request_id>:<verdict>:<step>``) so a
replay cannot double-apply: DONE deletes the row (the result in the commit body); BLOCKED sets
``DECISION <date>: <question> · Recommend: <answer>`` then releases; STOPPED releases
then ``DEFERRED <date>: stopped — <reason>``; FAILED releases then ``NEEDS PLAN <date>: …``.
Receipts: ``work.run_start | run_settle | run_refused | engine_tick``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.work.locations import work_dir, work_runs_dir
from agent_runtime.vocabulary import write_json_atomic
from agent_runtime.work.boards.work_store import receipts, until_done
from agent_runtime.work.boards.work_store.activity import record_view
from agent_runtime.chat_turn import SCHEDULE_ORIGIN_KEY
from agent_runtime.work.boards.work_store.board import RowTargets, board_rows, pick
from agent_runtime.work.boards.work_store.executor import (
    CAUSE_OUT_OF_TIME, Assignment, Brief, Executor, GoalMode, Outcome, RowEnding, Run, RunStatus, StopReason, Verdict,
)
from agent_runtime.work.boards.work_store.grammar import Op, Row, RowRef, Status, asks_owner, render_status, segment_text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.scheduler import RunTask

__layer__ = "lanes"
__all__ = [
    "DEFAULT_CAP",
    "TICK_SECONDS",
    "WRITE_BACKS",
    "RecordState",
    "RunRecord",
    "WorkEngine",
    "home_scope",
    "records",
    "start_work_engine",
]

logger = logging.getLogger(__name__)

TICK_SECONDS = 15.0
DEFAULT_CAP = 4
#: A write-back refused for one of these can never land: the row is not this run's any more.
_ABANDON = frozenset({Reason.ROW_GONE, Reason.NOT_CLAIMANT, Reason.ALREADY_TAKEN})
_ENDED = frozenset({RunStatus.SETTLED, RunStatus.STOPPED})
_TOKEN = re.compile(r"[^A-Za-z0-9_.-]")
_CONSTRAINT = "Work only this row; the engine writes its ending to the queue — do not edit the row yourself."


class RecordState(StrEnum):
    STARTING = "starting"
    RUNNING = "running"
    SETTLED = "settled"
    CLOSED = "closed"


@dataclass
class RunRecord:
    request_id: str
    ref: RowRef
    workspace_id: str
    persona_instance_id: str
    root_session_id: str
    client_message_id: str
    started_at: str
    state: RecordState
    who: str = ""
    run_id: str = ""
    ending: dict[str, str] | None = None
    error: str = ""
    #: A run of a repeating schedule: DONE releases the row instead of archiving it.
    repeats: bool = False
    #: The schedule key whose fire started the run: its ending is that schedule's ``last_result``.
    schedule: str = ""
    #: ``until_done`` when the claim (or the schedule) asked the run to keep going until the task is done.
    goal_mode: str = GoalMode.NONE.value

    def wire(self) -> dict[str, Any]:
        return {**asdict(self), "ref": asdict(self.ref), "state": self.state.value}

    @classmethod
    def from_wire(cls, raw: dict[str, Any]) -> RunRecord:
        return cls(**{**raw, "ref": RowRef.from_dict(raw["ref"]), "state": RecordState(raw["state"])})


# ── the write-back table ───────────────────────────────────────────────────

Step = tuple[str, Op, dict[str, Any]]


def _done(record: RunRecord, ending: RowEnding, date: str) -> list[Step]:
    # MUTATION: drop this arm and test_engine's "a repeating scheduled task stays open" reddens.
    if record.repeats:
        return [("done:release", Op.RELEASE, {})]
    return [("done", Op.CLOSE, {"outcome": "DONE", "date": date, "commit": ending.commit,
                                "result": " ".join(str(ending.result or "done").split())[:4000]})]


def _blocked(record: RunRecord, ending: RowEnding, date: str) -> list[Step]:
    status = render_status(Status.DECISION, date, segment_text(ending.question) or "the agent asked no question")
    status += f" · Recommend: {segment_text(ending.recommend) or 'none offered'}"
    return [("blocked:status", Op.SET_STATUS, {"status": status}), ("blocked:release", Op.RELEASE, {})]


def _stopped(record: RunRecord, ending: RowEnding, date: str) -> list[Step]:
    status = render_status(Status.DEFERRED, date, f"stopped — {segment_text(ending.reason) or 'no reason given'}")
    return [("stopped:release", Op.RELEASE, {}), ("stopped:status", Op.SET_STATUS, {"status": status})]


def _failed(record: RunRecord, ending: RowEnding, date: str) -> list[Step]:
    # MUTATION: drop the out-of-time arm and test_engine's "an out-of-time run's row says so" reddens.
    how = "ran out of time" if ending.cause == CAUSE_OUT_OF_TIME else "ended without a readable work_report"
    body = (f"work run {record.request_id} {how} "
            f"({segment_text(ending.reason, 200) or 'no detail'}); re-claim to retry")
    return [("failed:release", Op.RELEASE, {}),
            ("failed:status", Op.SET_STATUS, {"status": render_status(Status.NEEDS_PLAN, date, body)})]


WRITE_BACKS: dict[Verdict, Callable[[RunRecord, RowEnding, str], list[Step]]] = {
    Verdict.DONE: _done,
    Verdict.BLOCKED: _blocked,
    Verdict.STOPPED: _stopped,
    Verdict.FAILED: _failed,
}


#: Verdict -> the one line of the ending a schedule's ``last_result.detail`` shows.
_RESULT_DETAIL: dict[Verdict, Callable[[RowEnding], str]] = {
    Verdict.DONE: lambda ending: ending.result,
    Verdict.BLOCKED: lambda ending: ending.question,
    Verdict.STOPPED: lambda ending: ending.reason,
    Verdict.FAILED: lambda ending: ending.reason,
}


# ── the defaults the serve runs with ───────────────────────────────────────


def _default_sync(workspace_id: str) -> Any:
    from agent_runtime.work.boards.sync import synced

    return synced(workspace_id)


def _default_workspaces() -> list[str]:
    """Every workspace whose boards the tick syncs; none where the installed profile switches Work off.

    The phone ships ``agent_runtime.work.boards.service`` (kept code imports it unguarded) but switches it off: a board
    sync asks the git program (``work_store/writer.py::checkout_token``), which a phone does not have, and
    the tick failed every 15 s on the emulator (RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS).
    With no workspace the tick still settles and reaps its run records."""
    from agent_runtime.install_roots import runs_here

    # MUTATION: drop this check and test_phone_bundle_turn_closure's work-engine tick case reddens
    # (a git spawn and "work engine could not read workspace").
    if not runs_here("agent_runtime.work.boards.service"):
        return []
    from agent_runtime.work.boards.service import workspace_ids

    return workspace_ids()


def default_cap(workspace_id: str) -> int:
    """The workspace's ``max_concurrent_lanes``, else :data:`DEFAULT_CAP`."""

    from agent_runtime.store import WorkspaceStore

    try:
        return int(WorkspaceStore().get(workspace_id).max_concurrent_lanes or DEFAULT_CAP)
    except Exception:
        return DEFAULT_CAP


def _brief_text(row: Row, writer: Any) -> str:
    from agent_runtime.work.boards.wire import brief_text

    return brief_text(row, getattr(writer, "worktree", None))


def _token(value: str) -> str:
    return _TOKEN.sub("-", value)[:60]


# ── run records on disk ────────────────────────────────────────────────────


def _record_path(workspace_id: str, request_id: str) -> Path:
    return work_runs_dir(workspace_id) / f"{roots.safe_path_token(request_id)}.json"


def _save(record: RunRecord) -> None:
    write_json_atomic(_record_path(record.workspace_id, record.request_id), record.wire())


def _drop(record: RunRecord) -> None:
    try:
        _record_path(record.workspace_id, record.request_id).unlink()
    except FileNotFoundError:
        pass


def records() -> list[RunRecord]:
    """Every run record on this machine, oldest first (unreadable files are skipped, never fatal)."""

    found = []
    for path in sorted(work_dir().glob("*/runs/*.json")):
        try:
            found.append(RunRecord.from_wire(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError, KeyError):
            logger.warning("work run record %s is unreadable; skipped", path)
    return sorted(found, key=lambda record: (record.started_at, record.request_id))


class WorkEngine:
    """Claimed rows in, chat turns out, endings written back by row ID."""

    def __init__(
        self,
        *,
        executor: Executor,
        sync: Callable[[str], Any] | None = None,
        workspaces: Callable[[], list[str]] | None = None,
        cap_for: Callable[[str], int] | None = None,
        now: Callable[[], datetime] | None = None,
        brief_of: Callable[[Row, Any], str] | None = None,
        held: Callable[[str, Any], set[RowRef]] | None = None,
        after_tick: Callable[[], Any] | None = None,
    ) -> None:
        self.executor = executor
        # Rows another dispatcher runs (a batch lane's, dispatcher plan §3): claimed persona:<id> too,
        # but handed to their lane's ONE turn, never one engine run per row.
        self._held = held or (lambda _workspace_id, _view: set())
        self._after_tick = after_tick
        self._sync = sync or _default_sync
        self._workspaces = workspaces or _default_workspaces
        self._cap_for = cap_for or default_cap
        self._now = now or (lambda: datetime.now(UTC))
        self._brief_of = brief_of or _brief_text
        self._lock = threading.RLock()
        self._unreported: set[str] = set()
        self._refused: dict[RowRef, str] = {}
        # Runs that had already ended when this engine was built (before the runner's first pass):
        # their settle can never reach on_settle, so phase 1 fails them on the first tick.
        self._ended_before_boot = {
            record.request_id for record in records()
            if record.state is RecordState.RUNNING and self._status(record) in _ENDED
        }
        executor.on_settle(self.on_settle)

    # ── the tick ─────────────────────────────────────────────────────────

    def tick(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        counts["settled"] = self._settle_pending()
        for workspace_id in self._workspaces():
            try:
                counts.update(self._start_claimed(workspace_id))
            except Exception:
                logger.warning("work engine could not read workspace %s", workspace_id, exc_info=True)
        counts["reaped"] = self._reap()
        if self._after_tick is not None:
            try:
                self._after_tick()
            except Exception:
                logger.warning("work engine after-tick hook failed", exc_info=True)
        tally = {key: value for key, value in counts.items() if value}
        if tally:
            receipts.emit("work.engine_tick", counts=tally)
        return tally

    def _status(self, record: RunRecord) -> RunStatus | None:
        return self.executor.status(record.run_id) if record.run_id else None

    def _settle_pending(self) -> int:
        """Phase 1: fail runs that ended without reporting; retry owed write-backs."""

        done = 0
        for record in records():
            with self._lock:
                fresh = self._fresh(record)
                if fresh is None:
                    continue
                if fresh.state is RecordState.SETTLED:
                    done += self._write_back(fresh)
                elif fresh.state is RecordState.RUNNING:
                    done += self._unreported_end(fresh)
        return done

    def _fresh(self, record: RunRecord) -> RunRecord | None:
        path = _record_path(record.workspace_id, record.request_id)
        try:
            return RunRecord.from_wire(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _unreported_end(self, record: RunRecord) -> int:
        if self._status(record) not in _ENDED:
            self._unreported.discard(record.request_id)
            return 0
        if record.request_id in self._ended_before_boot:
            reason = "the run ended while the serve was down"
        elif record.request_id in self._unreported:
            reason = "the run ended and its settle never reached the engine"
        else:
            self._unreported.add(record.request_id)  # its on_settle may still be on its way
            return 0
        self._record_ending(record, RowEnding(Verdict.FAILED, reason=reason))
        return self._write_back(record)

    def _start_claimed(self, workspace_id: str) -> Counter[str]:
        """Phase 2: one run for each persona-claimed row with no live record, under the lane cap."""

        counts: Counter[str] = Counter()
        with self._lock:
            view = self._sync(workspace_id)
            held = self._held(workspace_id, view)
            live = {record.ref: record for record in records()
                    if record.workspace_id == workspace_id and record.state is not RecordState.CLOSED}
            read: dict[str, list[Row]] = {}
            for board in view.boards:
                writer = view.writers.get(board.key)
                if writer is None or board.read_root is None:
                    continue
                read[board.key] = board_rows(board)
                targets = RowTargets(read[board.key])
                for row in read[board.key]:
                    if row.taken is None or row.taken.persona_instance_id is None or row.ref in held:
                        continue  # untaken (the engine never claims), a session lane's claim, or a batch lane's
                    try:
                        targets.resolve(row.ref.slot, row.ref.id, note=row.ref.note)
                    except WorkRefused as refusal:
                        counts[self._refuse(row.ref, refusal.reason, refusal.detail)] += 1
                        continue
                    handed = self._hand_off(workspace_id, row, writer, live.get(row.ref))
                    counts.update([handed] if handed else [])
            try:
                # The workspace card's counts (``activity.record_view``): the tick has read every board anyway.
                record_view(workspace_id, view, read)
            except Exception:
                logger.warning("work engine could not record workspace %s's activity", workspace_id, exc_info=True)
        return counts

    def _hand_off(self, workspace_id: str, row: Row, writer: Any, record: RunRecord | None) -> str | None:
        """Start (or retry the start of) the row's run; ``started`` / ``refused``, None when it has one."""

        if record is not None and record.state is not RecordState.STARTING:
            return None
        if record is None:
            request_id = ":".join([_token(workspace_id), _token(row.ref.slot), row.ref.id,
                                   row.taken.date, os.urandom(3).hex()])
            # The goal mode kept with the claim (``runtime.work.claim`` ``goal_mode``); recorded on the run so
            # a retried start is the same run. MUTATION: pass ``GoalMode.NONE`` and test_until_done_claim's
            # "a claim that asked for it runs until done" reddens.
            goal_mode = GoalMode(until_done.kept(workspace_id, row.ref, row.taken.who))
            assignment = self._assignment(row, writer, request_id, goal_mode=goal_mode)
            refusal = self.executor.can_start(assignment)
            if refusal is None and self._running(workspace_id) >= self._cap_for(workspace_id):
                refusal = Reason.CAP_REACHED
            if refusal is not None:
                return self._refuse(row.ref, refusal, assignment.persona_instance_id)
            record = RunRecord(request_id, row.ref, workspace_id, assignment.persona_instance_id, "", "",
                               self._stamp(), RecordState.STARTING, who=row.taken.who, goal_mode=goal_mode.value)
            _save(record)
        return self._start(record, self._assignment(row, writer, record.request_id,
                                                    goal_mode=GoalMode(record.goal_mode)))

    def adopt(self, assignment: Assignment, origin: Mapping[str, Any]) -> Run:
        """A run started outside the claim scan -- a scheduled ``RunAssignment`` fire -- made an engine run.

        The row is claimed for the assignee (``persona:<instance_id>``, replayed by request id) unless the
        assignee already holds it, recorded, and started with ``origin`` through ``executor.start_from``,
        so its settle is written back like any engine run. One row per run (a run record is one row's).
        Refusals: ``schedule_invalid`` (not one row), ``row_gone``, ``already_taken`` (another claimant, or
        a live run of the row), and the executor's own.
        """

        if len(assignment.rows) != 1 or not assignment.rows[0].note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "a scheduled assignment needs one row with its queue note")
        with self._lock:
            workspace_id, row, writer = self._locate(assignment.rows[0])
            return self._adopt_row(workspace_id, row, writer, assignment, origin)

    def adopt_task(self, action: RunTask, request_id: str, origin: Mapping[str, Any], *, repeats: bool = False) -> Run:
        """A scheduled ``RunTask`` fire made an engine run: :meth:`adopt`, with the assignment built HERE.

        The brief is the row as it reads now (title, body, pointers, lent skills — :meth:`_assignment`),
        for the agent and goal mode the action names, so nothing is frozen at arm time. ``repeats`` marks a
        run of an ``every`` / ``cron`` schedule: its DONE releases the row for the next fire, and it is not
        started at all while the row asks the owner a question (``DECISION``, or ``BLOCKED … owner decision``
        — an earlier run's; ``task_not_ready`` with ``data.waits_on_owner``, which the scheduler records as a
        skipped fire: ``RT-SCHEDULE-REPEAT-RUNS-A-TASK-THAT-WAITS-ON-THE-OWNER``). The row is
        looked for in the action's workspace only; ``row_gone`` when it is not there.
        """

        if not action.note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "unbound task note; re-arm the schedule")
        with self._lock:
            target = RowRef(action.slot, action.note, action.task_id)
            workspace_id, row, writer = self._locate(target, workspace_id=action.workspace_id)
            # MUTATION: drop this arm and test_engine's "a repeating schedule waits for the owner's answer"
            # reddens (the agent is run again and asks the same question every fire).
            if repeats and asks_owner(row.status, row.status_body):
                raise WorkRefused(Reason.TASK_NOT_READY, "the task is waiting on your answer",
                                  data={"waits_on_owner": True})
            assignment = self._assignment(row, writer, request_id, persona=action.persona_instance_id,
                                          goal_mode=GoalMode(action.goal_mode))
            return self._adopt_row(workspace_id, row, writer, assignment, origin, repeats=repeats)

    def _adopt_row(self, workspace_id: str, row: Row, writer: Any, assignment: Assignment,
                   origin: Mapping[str, Any], *, repeats: bool = False) -> Run:
        who = f"persona:{assignment.persona_instance_id}"
        with self._lock:
            if row.taken is not None and row.taken.who != who:
                raise WorkRefused(Reason.ALREADY_TAKEN, row.taken.who)
            live = next((r.request_id for r in records()
                         if r.ref == row.ref and r.state is not RecordState.CLOSED),
                        None)
            if live is not None:
                raise WorkRefused(Reason.ALREADY_TAKEN, f"run {live}", data={"live_run": live})
            refusal = self.executor.can_start(assignment)
            if refusal is not None:
                raise WorkRefused(refusal, assignment.persona_instance_id)
            if row.taken is None:
                from agent_runtime.work.boards.work_store.writer import RowOp

                writer.apply(RowOp(row.ref, Op.CLAIM, who, f"{assignment.request_id}:claim", {}))
            record = RunRecord(assignment.request_id, row.ref, workspace_id, assignment.persona_instance_id, "", "",
                               self._stamp(), RecordState.STARTING, who=who, repeats=repeats,
                               schedule=str(origin.get(SCHEDULE_ORIGIN_KEY) or ""),
                               goal_mode=assignment.goal_mode.value)
            _save(record)
            return self._begin(record, lambda: self.executor.start_from(assignment, origin))

    def _locate(self, ref: RowRef, *, workspace_id: str | None = None) -> tuple[str, Row, Any]:
        """Resolve before claiming. An assignment has no workspace, so prove uniqueness across them."""
        match = None
        for found in ([workspace_id] if workspace_id is not None else self._workspaces()):
            view = self._sync(found)
            unread = view.refused.get(ref.slot)
            if unread is not None:
                # An unreadable board cannot establish absence (row_gone removes the schedule).
                raise unread
            board = pick(view.boards, ref.slot)
            writer = view.writers.get(board.key) if board is not None else None
            if board is None or writer is None or board.read_root is None:
                continue
            row = RowTargets(board_rows(board)).resolve(ref.slot, ref.id, note=ref.note)
            if row is None:
                continue
            if match is not None:
                raise WorkRefused(Reason.ROW_CHANGED, f"ambiguous task {ref.slot}/{ref.id} across workspaces")
            match = found, row, writer
        if match is None:
            raise WorkRefused(Reason.ROW_GONE, f"{ref.slot}/{ref.id}")
        return match

    def _assignment(self, row: Row, writer: Any, request_id: str, *, persona: str | None = None,
                    goal_mode: GoalMode = GoalMode.NONE) -> Assignment:
        """The row's assignment: for its claimant, or for ``persona`` (a scheduled task's agent).

        An ``UNTIL_DONE`` run is judged against the task's text and its tests (owner ruling 2026-11-12): the
        objective is the title and the body, and the test commands the body names are the goal's gates.
        """

        body = self._brief_of(row, writer)
        keeps_going = goal_mode is GoalMode.UNTIL_DONE
        brief = Brief(title=row.title,
                      objective=until_done.objective(row.title, body) if keeps_going else body or row.title,
                      inputs=(row.raw, *(f"`{pointer}`" for pointer in row.pointers)), constraints=(_CONSTRAINT,),
                      tests=until_done.gate_commands(body) if keeps_going else ())
        return Assignment((row.ref,), persona or row.taken.persona_instance_id, brief, request_id,
                          goal_mode=goal_mode, skills=row.skills)

    def _start(self, record: RunRecord, assignment: Assignment) -> str:
        try:
            self._begin(record, lambda: self.executor.start(assignment))
        except WorkRefused as refused:
            return self._refuse(record.ref, refused.reason, refused.detail)
        return "started"

    def _begin(self, record: RunRecord, start: Callable[[], Run]) -> Run:
        """Start the recorded run; a refused start drops the record (the row stays as it is) and re-raises."""

        try:
            run = start()
        except WorkRefused:
            _drop(record)
            raise
        record.run_id, record.root_session_id, record.client_message_id = (
            run.run_id, run.root_session_id, run.client_message_id)
        record.state = RecordState.RUNNING
        _save(record)
        self._refused.pop(record.ref, None)
        receipts.emit("work.run_start", ref=asdict(record.ref), request_id=record.request_id,
                      workspace_id=record.workspace_id, persona_instance_id=record.persona_instance_id,
                      run_id=run.run_id)
        return run

    def _refuse(self, ref: RowRef, reason: Reason, detail: str = "") -> str:
        """A refused start leaves the row as is; the receipt is logged once per (row, reason)."""

        if self._refused.get(ref) != reason.value:
            self._refused[ref] = reason.value
            receipts.emit("work.run_refused", ref=asdict(ref), reason=reason.value, detail=detail)
        return "refused"

    def _running(self, workspace_id: str) -> int:
        return sum(1 for record in records() if record.workspace_id == workspace_id
                   and record.state in (RecordState.STARTING, RecordState.RUNNING))

    def _reap(self) -> int:
        """Phase 3: a closed record has nothing left to do (its receipts are the history)."""

        closed = [record for record in records() if record.state is RecordState.CLOSED]
        for record in closed:
            _drop(record)
        return len(closed)

    # ── endings ──────────────────────────────────────────────────────────

    def on_settle(self, run: Run, outcome: Outcome) -> None:
        """The executor's callback: record the ending, then write it back."""

        with self._lock:
            record = next((r for r in records() if r.request_id == run.request_id), None)
            if record is None or record.state in (RecordState.SETTLED, RecordState.CLOSED):
                return
            ending = outcome.per_row.get(record.ref)
            if ending is None:
                verdict = Verdict.FAILED if outcome.per_row else outcome.verdict
                ending = RowEnding(verdict, reason="the run named no ending for this row")
            self._record_ending(record, replace(ending, commit=outcome.completion_commit))
            self._write_back(record)

    def stop(self, request_id: str, reason: StopReason = StopReason.OPERATOR) -> dict[str, Any]:
        """Stop a run: a send not yet begun is removed and the row deferred; a running turn is waited on."""

        with self._lock:
            record = next((r for r in records() if r.request_id == request_id), None)
            if record is None or record.state is not RecordState.RUNNING:
                return {"stopped": False, "detail": "no running work run"}
            receipt = self.executor.stop(record.run_id, reason)
            if receipt.get("stopped"):
                self._record_ending(record, RowEnding(Verdict.STOPPED, reason=f"{StopReason(reason).value} stop"))
                self._write_back(record)
            return receipt

    def _record_ending(self, record: RunRecord, ending: RowEnding) -> None:
        record.ending = {key: str(value) for key, value in asdict(ending).items()}
        record.state = RecordState.SETTLED
        _save(record)
        if record.schedule:
            self._note_schedule(record, ending)

    def _note_schedule(self, record: RunRecord, ending: RowEnding) -> None:
        """The run's ending as its schedule's ``last_result`` (``RT-SCHEDULE-PAUSE-END-AND-LAST-RESULT``).

        Its own file (``schedule_store.write_result``), so nothing of the scheduler's is locked or re-read
        here; a schedule since removed takes no result, and a failed write is logged, never the run's.
        """

        from agent_runtime.work.boards.work_store import schedule_store

        detail = _RESULT_DETAIL[ending.verdict](ending)
        if ending.cause == CAUSE_OUT_OF_TIME:
            detail = f"ran out of time ({detail})" if detail else "ran out of time"
        try:
            schedule_store.write_result(record.schedule, ending.verdict.value, at=self._now(), detail=detail,
                                        run_id=record.run_id)
        except Exception:
            logger.warning("schedule %s could not record its last result", record.schedule, exc_info=True)

    def _write_back(self, record: RunRecord) -> int:
        ending = RowEnding(**{**record.ending, "verdict": Verdict(record.ending["verdict"])})
        steps = WRITE_BACKS[ending.verdict](record, ending, self._now().date().isoformat())
        try:
            commits = self._apply(record, steps)
        except WorkRefused as refused:
            record.error = f"{refused.reason.value}: {refused.detail}"[:500]
            if refused.reason not in _ABANDON:
                _save(record)  # owed: the next tick retries (each step replays by request id)
                return 0
            commits = []
        except Exception as exc:
            record.error = f"{type(exc).__name__}: {exc}"[:500]
            _save(record)
            logger.warning("work write-back for %s failed; retried next tick", record.request_id, exc_info=True)
            return 0
        record.state = RecordState.CLOSED
        _save(record)
        until_done.forget(record.workspace_id, record.ref)
        receipts.emit("work.run_settle", ref=asdict(record.ref), request_id=record.request_id,
                      workspace_id=record.workspace_id, verdict=ending.verdict.value, commits=commits,
                      error=record.error or None)
        return 1

    def _apply(self, record: RunRecord, steps: list[Step]) -> list[str]:
        from agent_runtime.work.boards.work_store.writer import RowOp

        view = self._sync(record.workspace_id)
        board = pick(view.boards, record.ref.slot)
        writer = view.writers.get(board.key) if board is not None else None
        if writer is None:
            raise WorkRefused(Reason.SLOT_UNBOUND, record.ref.slot)
        commits = []
        for suffix, op, payload in steps:
            receipt = writer.apply(RowOp(record.ref, op, record.who, f"{record.request_id}:{suffix}", payload))
            commits += [receipt.commit] if receipt.commit else []
        return commits

    def _stamp(self) -> str:
        return self._now().isoformat(timespec="seconds")


def home_scope(home: Path | str | None) -> Any:
    """``process_home_scope(home)``, or nothing to bind when ``home`` is None."""

    import contextlib

    if home is None:
        return contextlib.nullcontext()
    from agent_runtime.install_roots import process_home_scope

    return process_home_scope(home)


def start_work_engine(
    *,
    stop_event: threading.Event,
    interval_s: float = TICK_SECONDS,
    engine: WorkEngine | None = None,
    home: Path | str | None = None,
    on_tick: Callable[[], Any] | None = None,
) -> threading.Thread:
    """Tick ``engine`` on a daemon thread until ``stop_event``; a failed tick is logged, never fatal.

    ``home`` is the serve's request home (the queued-send runner's), bound around every tick so the
    run records, the queue and the settles are read where the runner writes them. ``on_tick`` runs after
    each tick under the same home (the serve passes the executor's parked-goal waker); its failure is
    logged like a tick's.
    """

    if engine is None:
        from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor

        with home_scope(home):
            engine = WorkEngine(executor=PersonaTurnExecutor())

    def _loop() -> None:
        while not stop_event.is_set():
            try:
                with home_scope(home):
                    engine.tick()
                    if on_tick is not None:
                        on_tick()
            except Exception:
                logger.warning("work engine tick failed", exc_info=True)
            stop_event.wait(interval_s)

    thread = threading.Thread(target=_loop, name="harness-serve-work-engine", daemon=True)
    thread.start()
    return thread
