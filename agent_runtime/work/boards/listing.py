"""The list and inspect reads over a workspace's boards."""
from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any
from agent_runtime.work.boards.work_store import board as boards_store
from agent_runtime.work.boards.work_store.board import Board
from agent_runtime.work.boards.work_store.grammar import GROUP_SLUG, Row, RowRef, find, parse_note
from agent_runtime.work.boards.work_store.tasks import subtasks_of, task_holds_subtasks, task_of
from agent_runtime.work.boards.work_store.writer import NOTHING_UNSENT, Writer
from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.assignee import _assignee_token
from agent_runtime.work.boards.sync import _view_board, observed, record_activity, side_by_side, synced
from agent_runtime.work.boards.wire import _now, board_wire, project, status_word
from agent_runtime.work.boards.row_facts import RowIndex, archive_summary, principal_of
from agent_runtime.work.boards.sync_evidence import evidence
from agent_runtime.work.boards.work_store.checkout_remote import fetch_if_stale

__layer__ = "stores"
__all__ = ["list_work", "inspect", "archived_ending", "parent_task"]


def _row_filter(params: Mapping[str, Any], assignees: frozenset[str] | None = None):
    status = params.get("status")
    group = None if params.get("group") is None else _group_slug(params["group"])
    if assignees is None and params.get("assignee") is not None:
        assignees = frozenset({_assignee_token(params["assignee"])})
    return lambda row: ((status is None or status_word(row) == status)
                        and (group is None or row.group == group)
                        and (assignees is None or (row.assignee is not None and row.assignee.token in assignees)))


def _group_slug(value: Any) -> str:
    slug = text(value, maximum=120)
    if GROUP_SLUG.match(slug) is None:
        raise WorkRefused(Reason.INVALID, "a group is a slug [a-z0-9][a-z0-9.-]*")
    return slug


def list_work(scope, params, *, context=None, assignees: frozenset[str] | None = None):
    """One owner's boards, grouped board -> queue -> rows; ``assignees`` overrides ``params.assignee``
    with a SET of tokens (the agent view's instance id and its persona id, ``work.service``). A commit time not
    known yet is null and ``times_pending`` true: the list never waits for one. A read that is no observation has them
    worked out in the background."""

    if params.get("view", "all") != "all":
        raise WorkRefused(Reason.INVALID)
    observe = params.get("observe") is True
    view = (observed(scope.workspace_id) if observe
            else synced(scope.workspace_id, stale_ok=params.get("stale_ok") is True))
    keep = _row_filter(params, assignees)
    slot = params.get("slot")
    listed = [b for b in view.boards if slot is None or b.slot == slot]
    at = _now().isoformat(timespec="seconds")
    unknown: dict[str, set[str]] = {}

    def read_rows():
        index = RowIndex(scope, view, params)
        summary, boards = index.summary(keep, slot), []
        # MUTATION: work the times out here and test_a_list_answers_while_its_times_are_unknown waits for them.
        for board in listed:
            writer = None if board.key in index.refused else view.writer_of(board)
            refusal = index.refused.get(board.key) or view.refused.get(board.key)
            part, missing = _listed_board(board, writer, refusal, keep, context, index)
            boards.append(part)
            if missing:
                unknown[board.key] = missing
        return index, summary, boards

    checks: dict[str, list[Board]] = {}
    for board in listed:
        writer = view.writer_of(board)
        # Boards of one repository are looked at one after another: one fetch of its refs at a time.
        checks.setdefault(writer.checkout_key if writer else board.key, []).append(board)
    who = principal_of(scope, params)
    (index, summary, boards), *looked = side_by_side(
        [read_rows, *(partial(_check_remotes, group, view, who, at, observe) for group in checks.values())])
    found = {key: facts for group in looked for key, facts in group.items()}
    for board, part in zip(listed, boards):
        part.update(found[board.key])
        if board.key in index.refused:
            part["sync"] = evidence(board, None, at, who)
    summary["counts"]["on_board"] = sum(1 for board in boards for queue in board["queues"] for row in queue["rows"]
                                         if row["board"]["kind"] == "task" and row["board"]["column"])
    if not observe:
        def tell() -> None:
            if slot is None:
                record_activity(scope.workspace_id, view)

        tell()
        for key, missing in unknown.items():
            view.writers[key].work_out_times(missing, tell)
    return {"boards": boards, "cursor": None, "read_at": at, "stale": view.stale,
            "times_pending": bool(unknown), **summary}


def _check_remotes(group: list[Board], view, principal: str, at: str, observe: bool) -> dict[str, dict[str, Any]]:
    """Each board's ``unsent`` (edits a stopped process left are sent on), and its ``sync``: its own checkout against the remote, asked at most once a minute and never by an
    observation. A remote the board's sync could not reach is not asked again."""

    found = {}
    for board in group:
        writer = view.writer_of(board)
        if not observe and board.checkout and not board.local and not (writer and writer.stale):
            fetch_if_stale(board.checkout, "workspace" if board.is_default else "slot",
                           fetched=writer.tip if writer else None)
        unsent = writer.unsent() if writer else NOTHING_UNSENT
        if writer and unsent["count"] and not observe:
            writer.send_soon()
        found[board.key] = {"unsent": unsent, "sync": evidence(board, writer, at, principal)}
    return found


def _listed_board(board: Board, writer: Writer | None, refusal, keep, context, index) -> tuple[dict[str, Any], set[str]]:
    """The board with its rows, and the notes whose commit time is not known yet."""

    if writer is None or board.read_root is None:
        return {**board_wire(board, writer, refusal), "queues": []}, set()
    queues = [(note, meta, [r for r in found if keep(r)]) for note, meta, found in index.notes[board.slot]]
    paths = {note for note, _, rows in queues if rows}
    if board.brain_dir:
        paths.add(board.brain_dir)
    times = writer.note_commit_times(paths)
    listed = [{"note": note, **meta, "rows": [index.card(row, writer, context=context, program=meta["program"],
                                                     committed_at=times.get(note)) for row in rows]}
              for note, meta, rows in queues]
    return ({**board_wire(board, writer, refusal, committed_at=times.get(board.brain_dir)), "queues": listed},
            paths - times.keys())


def inspect(scope, params, *, context=None):
    task_id = text(params.get("task_id"))
    view = (observed(scope.workspace_id) if params.get("observe") is True
            else synced(scope.workspace_id, stale_ok=params.get("stale_ok") is True))
    board = _view_board(view, params.get("slot"))
    writer = view.writers[board.key]
    index = RowIndex(scope, view, params)
    if board.key in index.refused:
        raise index.refused[board.key]
    rows = index.archive if index.month else index.rows
    targets = boards_store.RowTargets(r for r in rows if not index.month or r.outcome.date[:7] == index.month)
    row = targets.resolve(board.slot, task_id)
    sync = evidence(board, writer, _now().isoformat(timespec="seconds"), index.authority.principal)
    if row is not None:
        return {"task": None if row.outcome else project(row, writer, context=context, detail=True),
                "ending": archive_summary(row) if row.outcome else None, "sync": sync, **index.details(row)}
    return {"task": None, "ending": None if index.month else archived_ending(board, writer, task_id),
            "sync": sync, "board": None, "subtasks": [], "drop_targets": []}


def archived_ending(board: Board, writer: Writer, task_id: str) -> dict[str, Any] | None:
    """An immutable archive outcome first; pre-archive git history is explicitly unrecorded."""
    for path in boards_store.archive_notes(board):
        note = path.relative_to(board.read_root).as_posix()
        row = find(parse_note(path.read_text(encoding="utf-8"), slot=board.slot, note=note, archived=True), task_id)
        if row is None or row.outcome is None or row.defects:
            continue
        history = writer.history(row.ref) or {}
        outcome = row.outcome
        return {**history, "outcome": outcome.kind.value, "date": outcome.date,
                "commit": history.get("commit") if outcome.commit == "here" else outcome.commit,
                "result": row.result, "archive_note": note, "words": outcome.words}
    old = writer.history(RowRef(board.slot, board.brain_dir or "", task_id))
    return {**old, "outcome": "unrecorded"} if old else None


def lane_branch_of(workspace_id: str, row: Row) -> str | None:
    """A task's row's batch lane branch ``q/<task>/<row>``, which an agent's claim of it names (a batch is a task,
    owner ruling 2026-12-21); None for a row in no visible task."""

    from agent_runtime.work.boards.batch.lane_git import lane_branch

    if row.group is None:
        return None
    task = task_of(row, [r for board in observed(workspace_id).boards for r in boards_store.board_rows(board)])
    return None if task is None else lane_branch(task.ref.id, row.ref.id)


def parent_task(workspace_id: str, row: Row) -> dict[str, Any] | None:
    """The claim door's task check (RT-QUEUE-TASKS-GRAMMAR; launcher plan QUEUE_TASKS_AND_SUBTASKS_2026-11-09 D3).

    A subtask (a row with ``group:``) is not claimable while its task holds its subtasks back
    (``tasks.task_holds_subtasks``: DEFERRED, NEEDS PLAN, a DECISION, or BLOCKED on an owner reason of its own); it
    refuses ``task_not_ready``, naming the task. The task is looked for in every brain the workspace's boards
    read (the slug or a dotted prefix of it); a task no visible brain holds lets the claim through, and the answer
    says so (``checked: false``). None for a row that is not a subtask.
    """

    if row.group is None:
        return None
    candidates = [r for board in observed(workspace_id).boards for r in boards_store.board_rows(board)]
    task = task_of(row, candidates)
    if task is None:
        return {"group": row.group, "task_id": None, "task_status": None, "checked": False,
                "detail": f"no visible brain has a task for `{row.group}`: the claim was not checked against one"}
    status = task.status.value if task.status is not None else None
    if task_holds_subtasks(task, (s.ref.id for s in subtasks_of(task, candidates))):
        raise WorkRefused(Reason.TASK_NOT_READY,
                          f"`{row.ref.id}` is a subtask of `{task.ref.id}`, which is {status or 'without a status'}: "
                          "the task's status holds every subtask back",
                          data={"task_id": task.ref.id, "task_status": status})
    return {"group": row.group, "task_id": task.ref.id, "task_status": status, "checked": True}
