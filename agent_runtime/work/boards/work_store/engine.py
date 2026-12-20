"""The Work engine: a claim on this machine starts its agent's turn at once; nothing ticks, nothing is recorded.

Owner rulings 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``,
``RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK``): board work keeps no run state. A row claimed
``**TAKEN <date> persona:<instance_id> on <machine>**`` (:meth:`WorkEngine.claimant`) is the whole run state: it is
running while the claimant's chat holds a queued or running Work turn, or a goal binding, naming the row
(:func:`live_runs`, read from the chat's send queue and goal bindings). A claim (``runtime.work.claim``, a drop on
the active column) or a schedule fire (:meth:`WorkEngine.adopt`, :meth:`WorkEngine.adopt_task`) only starts a
normal agent turn, at that moment; the agent marks its own row with its row tool (``boards.row_tool``), so the
engine writes no ending back. A row the agent never marks stays claimed until someone looks.

:meth:`WorkEngine.refusal` is asked BEFORE a claim is written: the executor's refusal, or ``cap_reached`` when the
workspace's live runs fill its lane cap, so a refused start leaves the row untouched. A claim for an agent that
lives on another machine is refused here (``persona_unavailable``); it reaches that machine through remote
dispatch (owner ruling, DAEMONS question 5).

Receipts: ``work.run_start``.
"""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn import chat_goal
from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store import until_done
from agent_runtime.work.boards.work_store.board import RowTargets, board_rows, pick
from agent_runtime.work.boards.work_store.executor import WORKSPACE_ORIGIN_KEY, Assignment, Brief, Executor, GoalMode, Run
from agent_runtime.work.boards.work_store.grammar import Op, Row, RowRef, asks_owner
from agent_runtime.work.boards.work_store.queue_notes import brief_text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.scheduler import RunTask

__layer__ = "lanes"
__all__ = [
    "DEFAULT_CAP",
    "REPEATS_ORIGIN_KEY",
    "WORKSPACE_ORIGIN_KEY",
    "LiveRun",
    "WorkEngine",
    "home_scope",
    "live_runs",
]

DEFAULT_CAP = 4
#: The origin key marking a run of a repeating schedule: the row tool's ``done`` releases its row for the next fire.
REPEATS_ORIGIN_KEY = "repeats"
_TOKEN = re.compile(r"[^A-Za-z0-9_.-]")
_CONSTRAINT = ("Work only this row. When you finish, or cannot go on, mark it yourself with the `work_row` tool "
               "(done, release, or set_status).")


def _token(value: str) -> str:
    return _TOKEN.sub("-", value)[:60]


def default_cap(workspace_id: str) -> int:
    """The workspace's ``max_concurrent_lanes``, else :data:`DEFAULT_CAP`."""

    from agent_runtime.store import WorkspaceStore

    try:
        return int(WorkspaceStore().get(workspace_id).max_concurrent_lanes or DEFAULT_CAP)
    except Exception:
        return DEFAULT_CAP


@dataclass(frozen=True)
class LiveRun:
    """One engine run as the chat holds it: a queued or running Work turn, or an until-done goal binding."""

    workspace_id: str
    request_id: str
    rows: tuple[RowRef, ...]
    root_session_id: str
    client_message_id: str
    repeats: bool = False

    @property
    def run_id(self) -> str:
        return f"{self.root_session_id}/{self.client_message_id}"


def _rows(raw: Any) -> tuple[RowRef, ...]:
    return tuple(ref for ref in map(RowRef.of, raw or []) if ref is not None)


def live_runs() -> list[LiveRun]:
    """Every engine run alive on this machine, read where it lives: the send queue's Work entries, then the goal
    bindings of until-done runs (a run between passes has no entry). A batch lane's turns name no workspace here
    and are not engine runs."""

    found: dict[str, LiveRun] = {}
    for entry in send_queue.entries_from(WORKSPACE_ORIGIN_KEY):
        origin = entry.args.get(send_queue.ORIGIN_ARG) or {}
        request = str(origin.get("work") or "")
        if request:
            found.setdefault(request, LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), request, _rows(origin.get("rows")),
                                              entry.root_session_id, entry.client_message_id,
                                              bool(origin.get(REPEATS_ORIGIN_KEY))))
    for bound in chat_goal.bindings():
        origin = dict(bound.turn_args or {}).get(send_queue.ORIGIN_ARG) or {}
        if isinstance(origin, Mapping) and origin.get(WORKSPACE_ORIGIN_KEY) and bound.request_id not in found:
            found[bound.request_id] = LiveRun(str(origin[WORKSPACE_ORIGIN_KEY]), bound.request_id,
                                              tuple(RowRef(*row) for row in bound.rows), bound.root_session_id,
                                              bound.cmid or f"work-{bound.request_id}",
                                              bool(origin.get(REPEATS_ORIGIN_KEY)))
    return list(found.values())


def _live_run_of(ref: RowRef) -> LiveRun | None:
    return next((run for run in live_runs() if ref in run.rows), None)


class WorkEngine:
    """Claims in, chat turns out. Holds no state of its own: every answer is read from the row and the chat."""

    def __init__(
        self,
        *,
        executor: Executor,
        sync: Callable[[str], Any] | None = None,
        workspaces: Callable[[], list[str]] | None = None,
        cap_for: Callable[[str], int] | None = None,
        brief_of: Callable[[Row, Any], str] | None = None,
        machine: Callable[[], str] | None = None,
    ) -> None:
        self.executor = executor
        # The boards come from the wiring (``boards.serve_hooks.engine_hooks``): an engine handed no board sync
        # finds no row for a schedule fire — a phone, whose profile switches the boards off.
        self._sync = sync or _no_boards
        self._workspaces = workspaces or list
        self._cap_for = cap_for or default_cap
        self._brief_of = brief_of or (lambda row, writer: brief_text(row, getattr(writer, "worktree", None)))
        self._machine = machine or _this_machine

    # ── the claim's half ─────────────────────────────────────────────────

    def claimant(self, persona_instance_id: str) -> str:
        """The ``who`` an agent's claim writes: ``persona:<id> on <machine>``, as a session lane's names its place."""

        return f"persona:{persona_instance_id} on {self._machine()}"

    def refusal(self, workspace_id: str, persona_instance_id: str) -> Reason | None:
        """What a start would meet, asked before the claim is written: the executor's refusal, then the cap."""

        probe = Assignment((), persona_instance_id, Brief(title="", objective=""), "probe")
        refusal = self.executor.can_start(probe)
        # MUTATION: drop the cap arm and test_work_claim_starts_the_turn's "the lane cap holds" reddens.
        if refusal is None and self.running(workspace_id) >= self._cap_for(workspace_id):
            return Reason.CAP_REACHED
        return refusal

    def running(self, workspace_id: str) -> int:
        return sum(1 for run in live_runs() if run.workspace_id == workspace_id)

    def start(self, workspace_id: str, row: Row, writer: Any, *, claim_request: str = "",
              goal_mode: GoalMode = GoalMode.NONE, origin: Mapping[str, Any] | None = None,
              persona: str | None = None) -> Run:
        """Start the claimed row's turn on its agent's chat root (``executor.start_from``).

        The run's request id is the claim's (or a fresh one), under the workspace's token, so a replayed claim
        converges on the one queued turn.
        """

        tail = _token(claim_request) if claim_request else os.urandom(4).hex()
        request_id = f"{_token(workspace_id)}:{_token(row.ref.slot)}:{row.ref.id}:{tail}"
        assignment = self._assignment(row, writer, request_id, persona=persona, goal_mode=goal_mode)
        run = self.executor.start_from(assignment, {**dict(origin or {}), WORKSPACE_ORIGIN_KEY: workspace_id})
        receipts.emit("work.run_start", ref=asdict(row.ref), request_id=request_id, workspace_id=workspace_id,
                      persona_instance_id=assignment.persona_instance_id, run_id=run.run_id)
        return run

    # ── a schedule fire ──────────────────────────────────────────────────

    def adopt(self, assignment: Assignment, origin: Mapping[str, Any]) -> Run:
        """A scheduled ``RunAssignment`` fire: the row is claimed for the assignee (unless it already holds it) and
        its turn started. Refusals: ``schedule_invalid`` (not one row), ``row_gone``, ``already_taken`` (another
        claimant, or a live run of the row), and the executor's own."""

        if len(assignment.rows) != 1 or not assignment.rows[0].note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "a scheduled assignment needs one row with its queue note")
        workspace_id, row, writer = self._locate(assignment.rows[0])
        return self._adopt_row(workspace_id, row, writer, assignment.persona_instance_id, assignment.request_id,
                               assignment.goal_mode, origin)

    def adopt_task(self, action: RunTask, request_id: str, origin: Mapping[str, Any], *, repeats: bool = False) -> Run:
        """A scheduled ``RunTask`` fire: :meth:`adopt`, with the brief built from the row as it reads now. A run of a
        repeating schedule is marked so its ``done`` releases the row for the next fire, and is not started while
        the row asks the owner a question (``task_not_ready`` with ``data.waits_on_owner``)."""

        if not action.note:
            raise WorkRefused(Reason.SCHEDULE_INVALID, "unbound task note; re-arm the schedule")
        target = RowRef(action.slot, action.note, action.task_id)
        workspace_id, row, writer = self._locate(target, workspace_id=action.workspace_id)
        # MUTATION: drop this arm and test_engine's "a repeating schedule waits for the owner's answer" reddens.
        if repeats and asks_owner(row.status, row.status_body):
            raise WorkRefused(Reason.TASK_NOT_READY, "the task is waiting on your answer", data={"waits_on_owner": True})
        return self._adopt_row(workspace_id, row, writer, action.persona_instance_id, request_id,
                               GoalMode(action.goal_mode), {**dict(origin), REPEATS_ORIGIN_KEY: bool(repeats)})

    def _adopt_row(self, workspace_id: str, row: Row, writer: Any, persona: str, request_id: str,
                   goal_mode: GoalMode, origin: Mapping[str, Any]) -> Run:
        who = self.claimant(persona)
        if row.taken is not None and row.taken.who != who:
            raise WorkRefused(Reason.ALREADY_TAKEN, row.taken.who)
        live = _live_run_of(row.ref)
        if live is not None:
            raise WorkRefused(Reason.ALREADY_TAKEN, f"run {live.request_id}", data={"live_run": live.run_id})
        refusal = self.refusal(workspace_id, persona)
        if refusal is not None:
            raise WorkRefused(refusal, persona)
        if row.taken is None:
            from agent_runtime.work.boards.work_store.writer import RowOp

            writer.apply(RowOp(row.ref, Op.CLAIM, who, f"{request_id}:claim", {}))
        return self.start(workspace_id, row, writer, claim_request=request_id, goal_mode=goal_mode,
                          origin=origin, persona=persona)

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


def _no_boards(workspace_id: str) -> Any:
    raise WorkRefused(Reason.SLOT_UNBOUND, f"no board sync was handed to this engine ({workspace_id})")


def _this_machine() -> str:
    from agent_runtime.work.boards.work_store.brain_skeleton import this_machine

    return this_machine()


def home_scope(home: Path | str | None) -> Any:
    """``process_home_scope(home)``, or nothing to bind when ``home`` is None."""

    if home is None:
        return contextlib.nullcontext()
    from agent_runtime.install_roots import process_home_scope

    return process_home_scope(home)
