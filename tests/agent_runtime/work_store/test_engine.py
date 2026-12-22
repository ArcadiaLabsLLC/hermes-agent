"""Row turns: a claim or a schedule fire starts its agent's turn; nothing ticks and nothing is recorded.

Owner rulings 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``): the row's
claim (``persona:<id> on <machine>``) and the chat's queued Work turn are the whole run state. A fake executor
queues each started turn on the real send queue (as ``PersonaTurnExecutor.start_from`` does), so ``live_runs`` reads
it; a fake writer applies each ``RowOp`` to a real note with the real ``grammar.apply``.
"""

from __future__ import annotations

import functools
from pathlib import Path

import pytest

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.work import Synced
from agent_runtime.work import Board
from agent_runtime.work import live_runs
from agent_runtime.work.boards.work_store import engine
from agent_runtime.chat_turn.engine.queue_turn import Queued
from agent_runtime.work.boards.work_store.executor import GoalMode
from agent_runtime.work import Op, Status, apply as apply_line, archive_note_for, find, parse_note, row_defects
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.work import Receipt

WS = "ws_work_test"
BRAIN = "Repo_Brain/20 — Active Initiatives"
NOTE = f"{BRAIN}/q.md"
HEAD = "---\ntype: queue\nprogram: test\n---\n\n## Open\n\n"
DATE = "2026-10-18"


def _row(row_id: str, taken: str | None = None, status: str = f"READY {DATE}") -> str:
    line = f"- **`{row_id}` — do {row_id.lower()}** · `docs/{row_id}.md` · {status}"
    return line + (f" · **TAKEN {DATE} {taken}**" if taken else "")


class FakeWriter:
    def __init__(self, root: Path) -> None:
        self.worktree = root
        self.ops = []
        self.seen: set[str] = set()
        self.fail_next: Reason | None = None

    def apply(self, op):
        self.ops.append(op)
        if op.request_id in self.seen:
            return Receipt(op.ref, op.op, op.who, op.request_id, "replayed", 0, False, True, f"work.row_{op.op}")
        if self.fail_next is not None:
            reason, self.fail_next = self.fail_next, None
            raise WorkRefused(reason, "planted")
        path = self.worktree / op.ref.note
        lines = path.read_text(encoding="utf-8").split("\n")
        row = find(parse_note("\n".join(lines), slot=op.ref.slot, note=op.ref.note), op.ref.id)
        if row is None:
            raise WorkRefused(Reason.ROW_GONE, op.ref.id)
        edited = apply_line(row.raw, op.op, who=op.who, date=DATE, payload=dict(op.payload))
        if op.op is Op.CLOSE:
            archive = self.worktree / archive_note_for(op.ref.note, DATE)
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_text((archive.read_text(encoding="utf-8") if archive.exists() else "") + edited + "\n", encoding="utf-8")
            del lines[row.line_no - 1]
        elif edited is None:
            del lines[row.line_no - 1]
        else:
            lines[row.line_no - 1] = edited
        path.write_text("\n".join(lines), encoding="utf-8")
        self.seen.add(op.request_id)
        return Receipt(op.ref, op.op, op.who, op.request_id, f"c{len(self.seen)}", 0, False, False,
                       f"work.row_{op.op}")




class FakeExecutor:
    """``start_from`` queues the turn on the real send queue with the origin the real executor writes."""

    def __init__(self) -> None:
        self.started = []
        self.origins = []
        self.refuse: Reason | None = None

    def can_start(self, a):
        return self.refuse

    def start_from(self, a, origin, workdir=None):
        self.started.append(a)
        self.origins.append(dict(origin))
        cmid = f"work-{a.request_id}"
        send_queue.enqueue("root", cmid, {send_queue.ORIGIN_ARG: {**origin, "kind": "work", "work": a.request_id,
                                                                    "rows": [ref.items() for ref in a.rows]}})
        return Queued(f"root/{cmid}", "now", 1, False)

    def settle(self, a) -> None:
        """The turn ended: its queue entry goes, as the runner removes it."""
        send_queue.remove("root", f"work-{a.request_id}")


@pytest.fixture
def board(tmp_path):
    def make(*rows: str) -> tuple[FakeWriter, Board]:
        (tmp_path / BRAIN).mkdir(parents=True, exist_ok=True)
        (tmp_path / NOTE).write_text(HEAD + "".join(row + "\n" for row in rows), encoding="utf-8")
        board = Board(WS, "repo", tmp_path, BRAIN, "main", None, True, True, False, tmp_path)
        return FakeWriter(tmp_path), board
    return make


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    monkeypatch.setattr(engine, "_this_machine", lambda: "machine-a")
    monkeypatch.setattr(engine, "default_cap", lambda ws: 4)


def _door(writer, board, executor=None, *, workspaces=None, sync=None):
    """``engine.fire_row`` bound as the serve binds it: to the executor and the (fake) boards."""
    executor = executor or FakeExecutor()
    sync = sync or (lambda ws: Synced([board], {"repo": writer}, False))
    return functools.partial(engine.fire_row, executor, sync=sync, workspaces=workspaces or (lambda: [WS])), executor


def _rows(writer: FakeWriter):
    return {row.ref.id: row for row in parse_note((writer.worktree / NOTE).read_text(encoding="utf-8"),
                                                  slot="repo", note=NOTE)}




def _scheduled(board, *rows):
    from datetime import UTC, datetime

    from agent_runtime.work.boards.work_store.executor import Assignment
    from agent_runtime.work.boards.work_store.models import Brief
    from agent_runtime.work import RowRef
    from agent_runtime.work import RunAssignment, Trigger
    from agent_runtime.work_schedules import ServeTickScheduler

    writer, b = board(*rows)
    door, executor = _door(writer, b)
    at = datetime(2026, 10, 18, 12, 0, tzinfo=UTC)
    scheduler = ServeTickScheduler(executor=executor, machine=lambda: "machine-a", clock=lambda: at,
                                   start_row=door)
    assignment = Assignment((RowRef("repo", NOTE, "RT-S"),), "inst-1",
                            Brief(title="nightly", objective="Run the nightly row."), "ws:repo:RT-S:x")
    scheduler.arm("nightly", Trigger.at_utc(at), RunAssignment(assignment))
    [fire] = scheduler.tick(at)
    return writer, executor, assignment, fire


def test_a_scheduled_assignment_claims_its_row_for_this_machine_and_starts_one_turn(board):
    """Killing mutation: ``fire_row`` starts the turn without writing the claim → the row is never TAKEN, red."""

    writer, executor, assignment, fire = _scheduled(board, _row("RT-S"))

    assert fire["refused"] is None and executor.origins[0]["schedule"] == "nightly"
    assert _rows(writer)["RT-S"].taken.who == "persona:inst-1 on machine-a"
    [run] = live_runs()
    assert run.workspace_id == WS and [ref.id for ref in run.rows] == ["RT-S"] and len(executor.started) == 1
    assert [op.op for op in writer.ops] == [Op.CLAIM], "a fire writes nothing but the claim"


def test_a_scheduled_assignment_on_a_row_another_claimant_holds_is_refused(board):
    writer, executor, _assignment, fire = _scheduled(board, _row("RT-S", taken="lane-x"))

    assert fire["refused"] == Reason.ALREADY_TAKEN.value and executor.started == [] and live_runs() == []
    assert writer.ops == []


def test_a_refused_start_leaves_the_row_untouched(board):
    """Killing mutation: ``fire_row`` writes the claim before asking ``start_refusal`` → the row is TAKEN, red."""

    from agent_runtime.work import RowRef

    writer, b = board(_row("RT-S"))
    door, executor = _door(writer, b)
    executor.refuse = Reason.PERSONA_UNAVAILABLE
    with pytest.raises(WorkRefused) as refused:
        door(RowRef("repo", NOTE, "RT-S"), "inst-1", "r1", GoalMode.NONE, {})
    assert refused.value.reason is Reason.PERSONA_UNAVAILABLE
    assert writer.ops == [] and _rows(writer)["RT-S"].taken is None and executor.started == []


@pytest.mark.parametrize(("workspaces", "note", "detail"), [
    ([WS], "another.md", "different note"),
    ([WS, "ws_second"], NOTE, "across workspaces"),
])
def test_an_assignment_cannot_pick_the_first_workspace_or_ignore_its_note(board, workspaces, note, detail):
    from agent_runtime.work import RowRef

    writer, b = board(_row("RT-S"))
    door, executor = _door(writer, b, workspaces=lambda: workspaces)
    with pytest.raises(WorkRefused, match=detail) as caught:
        door(RowRef("repo", note, "RT-S"), "inst-1", "nightly", GoalMode.NONE, {})
    assert caught.value.reason is Reason.ROW_CHANGED
    assert writer.ops == [] and not executor.started and not live_runs()


def _task_schedule(board, *rows, minutes=5, goal_mode="none"):
    from datetime import UTC, datetime, timedelta

    from agent_runtime.work import RunTask, Trigger
    from agent_runtime.work_schedules import ServeTickScheduler

    writer, b = board(*rows)
    boards = {"sync": lambda ws: Synced([b], {"repo": writer}, False)}
    door, executor = _door(writer, b, sync=lambda ws: boards["sync"](ws))
    at = datetime(2026, 10, 18, 12, 0, tzinfo=UTC)
    scheduler = ServeTickScheduler(executor=executor, machine=lambda: "machine-a", clock=lambda: at,
                                   start_row=door)
    scheduler.arm("nightly", Trigger.every(minutes), RunTask(WS, "repo", "RT-S", "inst-1", GoalMode(goal_mode), note=NOTE))
    return writer, boards, executor, scheduler, [at + timedelta(minutes=minutes * n) for n in (1, 2, 3)]


def _release(writer: FakeWriter, row_id: str) -> None:
    """What the agent's ``done`` on a repeating run writes: the row released, open for the next fire."""
    from agent_runtime.work import RowOp

    row = _rows(writer)[row_id]
    writer.apply(RowOp(row.ref, Op.RELEASE, row.taken.who, f"release-{len(writer.ops)}", {}))


def test_a_repeating_scheduled_task_marks_its_run_and_each_fire_reads_the_row_as_it_is_then(board):
    """Killing mutations: ``fire_row`` drops ``REPEATS_ORIGIN_KEY`` → the run is not marked repeating (the row
    tool's done would archive the row), red; ``fire_row`` reusing the first fire's assignment → stale brief, red."""

    writer, _boards, executor, scheduler, (t1, t2, _t3) = _task_schedule(board, _row("RT-S"), goal_mode="until_done")
    [fire] = scheduler.tick(t1)
    assert fire["refused"] is None and fire["request_id"] == "nightly:20261018T120500Z"
    [first] = executor.started
    assert first.persona_instance_id == "inst-1" and first.goal_mode.value == "until_done"
    assert first.brief.title == "do rt-s" and executor.origins[0]["repeats"] is True
    assert [run.repeats for run in live_runs()] == [True]
    assert _rows(writer)["RT-S"].taken.who == "persona:inst-1 on machine-a"
    executor.settle(first)
    _release(writer, "RT-S")
    assert row_defects(_rows(writer)["RT-S"].raw) == []
    note = writer.worktree / NOTE
    note.write_text(note.read_text(encoding="utf-8").replace("do rt-s", "do the edited thing"), encoding="utf-8")
    [fire] = scheduler.tick(t2)
    assert fire["refused"] is None
    second = executor.started[1]
    assert second.brief.title == "do the edited thing" and "do the edited thing" in second.brief.inputs[0]


def test_a_scheduled_task_whose_row_is_gone_removes_its_schedule(board):
    from agent_runtime.work import schedule_store

    writer, _boards, executor, scheduler, (t1, _t2, _t3) = _task_schedule(board, _row("RT-OTHER"))
    [receipt] = scheduler.tick(t1)
    assert receipt["kind"] == "schedule.abandoned" and receipt["reason"] == "row_gone"
    assert executor.started == [] and schedule_store.load_all() == [] and writer.ops == []


def test_a_scheduled_task_whose_board_cannot_be_read_keeps_its_schedule(board):
    """A sync refusal holds the fire, never "the row is gone".
    Killing mutation: ``_find_row`` ignores ``view.refused`` → the fire reads ``row_gone`` and abandons, red."""

    from agent_runtime.work import schedule_store

    _writer, boards, executor, scheduler, (t1, _t2, _t3) = _task_schedule(board, _row("RT-S"))
    boards["sync"] = lambda ws: Synced([], {}, False, {"repo": WorkRefused(Reason.UNAVAILABLE, "fetch failed")})
    [fire] = scheduler.tick(t1)
    assert fire["kind"] == "schedule.queued" and fire["reason"] == Reason.UNAVAILABLE.value  # due until it reads
    assert [r.key for r in schedule_store.load_all()] == ["nightly"] and executor.started == []


def test_a_scheduled_task_fire_while_its_last_turn_is_queued_starts_no_second_run(board):
    """The live run is read from the chat's queue. Killing mutation: ``fire_row`` skips ``_live_run_of`` → a
    second turn is started, red."""

    _writer, _boards, executor, scheduler, (t1, t2, _t3) = _task_schedule(board, _row("RT-S"))
    scheduler.tick(t1)
    [fire] = scheduler.tick(t2)
    assert fire["kind"] == "schedule.skipped" and fire["run_id"].startswith("root/work-")
    assert len(executor.started) == 1


def test_a_repeating_schedule_waits_for_the_owners_answer_before_it_runs_the_task_again(board):
    """RT-SCHEDULE-REPEAT-RUNS-A-TASK-THAT-WAITS-ON-THE-OWNER: a row that asks the owner is not re-run every fire;
    the fire is skipped (no count) until the row is answered. A NEEDS PLAN row is retried."""

    from agent_runtime.work import schedule_store

    writer, _boards, executor, scheduler, (t1, t2, t3) = _task_schedule(board, _row("RT-S"))
    scheduler.tick(t1)
    executor.settle(executor.started[0])
    note = writer.worktree / NOTE
    text = note.read_text(encoding="utf-8")
    line = next(l for l in text.split("\n") if "RT-S" in l)
    note.write_text(text.replace(line, _row("RT-S", status=f"DECISION {DATE}: ship on Friday? · Recommend: yes")),
                    encoding="utf-8")
    [skipped] = scheduler.tick(t2)
    assert skipped["kind"] == "schedule.skipped" and skipped["reason"] == "waits_on_owner"
    assert len(executor.started) == 1
    result = schedule_store.last_result("nightly")
    assert result["verdict"] == "skipped" and result["detail"] == "the task is waiting on your answer"
    assert result["run_id"] is None and schedule_store.load_one("nightly").fires == 1
    text = note.read_text(encoding="utf-8")
    line = next(l for l in text.split("\n") if "RT-S" in l)
    note.write_text(text.replace(line, _row("RT-S", status=f"NEEDS PLAN {DATE}: the last run failed")), encoding="utf-8")
    [fire] = scheduler.tick(t3)
    assert fire["kind"] == "schedule.fire" and fire["refused"] is None and len(executor.started) == 2


def test_a_claim_that_asked_for_it_runs_until_done_judged_against_the_tasks_text_and_tests(board):
    writer, b = board(f"- **`RT-A` — do rt-a** · brief: `docs/RT-A.md` · READY {DATE} · **TAKEN {DATE} persona:inst-1 on machine-a**")
    (writer.worktree / "docs").mkdir()
    (writer.worktree / "docs" / "RT-A.md").write_text("Answer every thread.\nTests: `pytest tests/inbox`", encoding="utf-8")
    executor = FakeExecutor()
    engine.start_row_turn(executor, WS, _rows(writer)["RT-A"], writer, persona="inst-1", claim_request="c1",
                          goal_mode=GoalMode.UNTIL_DONE)
    [kept] = executor.started
    assert kept.goal_mode is GoalMode.UNTIL_DONE and kept.persona_instance_id == "inst-1"
    assert kept.brief.objective == "do rt-a\n\nAnswer every thread.\nTests: `pytest tests/inbox`"
    assert kept.brief.tests == ("pytest tests/inbox",)
    assert any("work_row" in line for line in kept.brief.constraints), "the brief asks the agent to mark its row"


def test_a_row_with_skills_hands_them_to_the_assignment(board):
    """p10-work S1: ``Assignment.skills`` is DERIVED from the row's ``skills:`` segment, never a pointer."""

    lent = f"- **`RT-L` — lend** · `docs/RT-L.md` · skills: `git-workflow`, `eternia/qa` · READY {DATE} · **TAKEN {DATE} persona:inst-1 on machine-a**"
    writer, b = board(lent)
    executor = FakeExecutor()
    engine.start_row_turn(executor, WS, _rows(writer)["RT-L"], writer, persona="inst-1", claim_request="c1")
    [assignment] = executor.started
    assert assignment.skills == ("git-workflow", "eternia/qa")
    assert "`git-workflow`" not in assignment.brief.inputs[1:]


def test_the_lane_cap_counts_the_workspaces_queued_work_turns(board):
    """The cap reads live runs from the chat, never a record. Killing mutation: ``start_refusal`` drops its cap arm →
    the fifth start is not refused, red."""

    writer, b = board(*(_row(f"RT-{n}", "persona:inst-1 on machine-a") for n in range(5)))
    executor = FakeExecutor()
    rows = _rows(writer)
    for n in range(4):
        assert engine.start_refusal(executor, WS, "inst-1") is None
        engine.start_row_turn(executor, WS, rows[f"RT-{n}"], writer, persona="inst-1", claim_request=f"c{n}")
    assert engine.agent_runs(WS) == {"running": 4, "cap": 4}, "what runtime.work.list shows the board"
    assert engine.start_refusal(executor, WS, "inst-1") is Reason.CAP_REACHED
    assert engine.start_refusal(executor, "ws_other", "inst-1") is None, "another workspace's lanes are its own"
    with pytest.raises(WorkRefused) as refused:
        engine.start_row_turn(executor, WS, rows["RT-4"], writer, persona="inst-1", claim_request="c4")
    assert refused.value.reason is Reason.CAP_REACHED and len(executor.started) == 4
    executor.settle(executor.started[0])
    assert engine.start_refusal(executor, WS, "inst-1") is None
