"""A workspace's boards read after the writer's sync (steps 1–3 of §5 of the plan) or observed without one, and the board a slot-less start lands in.

Reads come from hermes's own worktree of each slot after ``Writer.sync`` (steps 1–3 of §5).

The default brain is machine-local (ruling 2026-10-18) and is the WORKSPACE's own brain: it stays listed
beside every bound repo brain (owner ruling 2026-11-02, RT-WORK-WORKSPACE-BRAIN-KEPT, retiring the move of
its rows into the first repo brain); a slot-less ``start`` still lands in a repo brain first (``_create_target``).
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any
from agent_runtime.work.boards.work_store import board as boards_store
from agent_runtime.work.boards.work_store.board import Board
from agent_runtime.work.boards.work_store.brain_skeleton import this_machine
from agent_runtime.work.boards.work_store.left_board import board_to_write
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.worktrees import checkout_token, work_worktree_for

if TYPE_CHECKING:  # a serve looks at its boards as it starts and writes to none
    from agent_runtime.work.boards.work_store.writer import Writer

__layer__ = "stores"

logger = logging.getLogger(__name__)
__all__ = ["Synced", "writer_for", "worktree_brain", "SYNC_WORKERS", "synced", "observed"]


@dataclass(frozen=True)
class Synced:
    """A workspace's boards read from hermes's worktrees, with the writer of each readable one."""

    boards: list[Board]
    #: Keyed by :attr:`Board.key` (the slot).
    writers: dict[str, Writer]
    stale: bool
    #: Keyed like ``writers``: the board whose sync refused, and why (RT-WORK-LIST-ONE-BOARD-REFUSAL). One whose
    #: remote did not answer keeps its writer too: the rows it held are listed, stale.
    refused: dict[str, WorkRefused] = field(default_factory=dict)

    @property
    def read_roots(self) -> dict[str, Path]:
        return {key: writer.worktree for key, writer in self.writers.items()}

    @property
    def stale_boards(self) -> frozenset[str]:
        """The boards whose rows may be behind their remote's: nothing is offered on them, and on them alone."""

        return frozenset({key for key, writer in self.writers.items() if writer.stale} | self.refused.keys())

    def writer_of(self, board: Board) -> Writer | None:
        return self.writers.get(board.key)


def writer_for(board: Board) -> Writer:
    from agent_runtime.work.boards.work_store.writer import Writer

    return Writer(board, machine_id=this_machine(), to_write=board_to_write)


def worktree_brain(board: Board) -> Board:
    """``board``, its brain found in HERMES'S worktree of the slot when its checkout holds none.

    ``create_brain`` commits a slot's brain in hermes's own worktree and pushes it to the slot's origin;
    the operator's checkout never holds it until the operator pulls, so discovery in the checkout alone
    kept the slot brain-less on every read (RT-WORK-LIST-READS-CREATED-BRAIN). The worktree is the one
    the slot's writer resolves (``work_worktree_for`` keyed by the checkout); no git runs but the
    checkout token's ``rev-parse``.
    """

    if board.brain_dir is not None or not board.bound_here or board.checkout is None:
        return board
    worktree = work_worktree_for(board.workspace_id, board.slot, checkout_token(board.checkout))
    if not (worktree / ".git").exists():
        return board
    found = boards_store.brain_dir_of(worktree, {})
    return board if found is None else replace(board, read_root=worktree, brain_dir=found)


#: At most this many boards sync at once (each sync is a handful of short git processes and one fetch).
SYNC_WORKERS = 8


def synced(workspace_id: str, *, stale_ok: bool = False, slot: str | None = None, ask: bool = True) -> Synced:
    """Every bound board's worktree synced to its tip (``Writer.sync``), the boards read from them.

    The boards sync AT ONCE (RT-WORK-LIST-SYNC-SERIAL-BOARDS: one after another, four boards' fetches and
    resets were most of a 960-row list): one thread per git repository, so boards sharing a checkout's
    repository still sync one after another (one fetch of its refs at a time), and a board whose writer
    admission this thread already holds syncs here, reentrantly, never in a thread that would wait on it.
    Every board still syncs on every call: what the list returns and how fresh it is are unchanged.
    """

    writers: dict[str, Writer] = {}
    refused: dict[str, WorkRefused] = {}
    order: list[str] = []
    groups: dict[str, list[tuple[str, Writer]]] = {}
    inline: list[tuple[str, Writer]] = []
    for board in map(worktree_brain, boards_store.workspace_boards(workspace_id)):
        if board.bound_here and board.brain_dir and slot in (None, board.slot):
            writer = writer_for(board)
            order.append(board.key)
            try:
                key = writer.checkout_key
            except WorkRefused as refusal:
                refused[board.key] = refusal
                continue
            if writer.held_here():
                inline.append((board.key, writer))
            else:
                groups.setdefault(key, []).append((board.key, writer))

    def run(group: list[tuple[str, Writer]]) -> dict[str, WorkRefused | None]:
        answers: dict[str, WorkRefused | None] = {}
        for board_key, writer in group:
            try:
                writer.sync(stale_ok=stale_ok, ask=ask)
                answers[board_key] = None
            except WorkRefused as refusal:
                # One board's refusal is that board's answer, never the whole read's
                # (RT-WORK-LIST-ONE-BOARD-REFUSAL): every other board still syncs and lists.
                answers[board_key] = refusal
        return answers

    answers = run(inline)
    batches = list(groups.values())
    for done in side_by_side([partial(run, batch) for batch in batches]):
        answers.update(done)
    every = {board_key: writer for board_key, writer in [*inline, *(pair for batch in batches for pair in batch)]}
    for board_key in order:
        if board_key in refused:
            continue
        writer, refusal = every[board_key], answers[board_key]
        if refusal is not None:
            refused[board_key] = refusal
        # MUTATION: list it with no rows and test_a_remote_that_never_answers's silent board is empty.
        if refusal is None or (refusal.reason is Reason.FETCH_FAILED and writer.holds_rows()):
            writers[board_key] = writer
    roots = {key: writer.worktree for key, writer in writers.items()}
    return Synced(boards_store.workspace_boards(workspace_id, read_roots=roots), writers,
                  any(writer.stale for writer in writers.values()), refused)


def side_by_side(jobs: list[Callable[[], Any]]) -> list[Any]:
    """Every job's answer, in order; they run at once: the first in this thread, the others in its context."""

    if len(jobs) < 2:
        return [job() for job in jobs]
    with ThreadPoolExecutor(max_workers=min(SYNC_WORKERS, len(jobs) - 1), thread_name_prefix="work-sync") as pool:
        rest = [pool.submit(copy_context().run, job) for job in jobs[1:]]
        return [jobs[0](), *(done.result() for done in rest)]


def record_activity(workspace_id: str, view: Synced) -> None:
    """The workspace card's task counts and task time (``activity.record_view``) from a whole-workspace synced view,
    after a Work list read, once its commit times are known, or a row write: they rode the Work engine's 15 s board
    sweep, which is gone (RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK). A failure is logged, never
    the caller's."""

    from agent_runtime.work.boards.work_store.activity import record_view
    from agent_runtime.work.boards.work_store.board import board_rows

    try:
        # MUTATION: drop this call and test_activity's "a whole-workspace sync records the counts" reddens.
        record_view(workspace_id, view, {board.key: board_rows(board) for board in view.boards
                                         if board.key in view.writers and board.read_root is not None})
    except Exception:
        logger.warning("workspace %s's task activity was not recorded", workspace_id, exc_info=True)


def observed(workspace_id: str, *, slot: str | None = None, but: str | None = None) -> Synced:
    """An OBSERVATION read (RT-WORK-OBSERVATION-READ): the boards as hermes's worktrees hold them now.

    No ``Writer.sync`` (no worktree add, fetch, reset or clean), no row
    write: a board is read from its existing worktree only, and one without a worktree is listed with no
    queues. ``stale`` is true unless every read worktree sits at its local tip; a remote tip is never
    fetched here, so "not stale" means "at the last fetched tip", never "at the remote".
    """

    def held(board: Board) -> Writer | None:
        writer = writer_for(board)
        try:
            if not (writer.worktree / ".git").exists():
                return None
        except WorkRefused:
            return None
        writer.stale = not writer.at_tip()
        return writer

    boards = [board for board in map(worktree_brain, boards_store.workspace_boards(workspace_id))
              if board.bound_here and board.brain_dir and slot in (None, board.slot) and board.slot != but]
    found = side_by_side([partial(held, board) for board in boards])
    writers = {board.key: writer for board, writer in zip(boards, found) if writer is not None}
    stale = any(writer is None or writer.stale for writer in found)
    roots = {key: writer.worktree for key, writer in writers.items()}
    return Synced(boards_store.workspace_boards(workspace_id, read_roots=roots), writers, stale)


def synced_to_write(workspace_id: str, slot: Any, *, claims: bool = False) -> tuple[Synced, Board]:
    """The view a write of one row works on: every board as this machine holds it. Only a write that ``claims`` asks a
    remote first, its own board's."""

    text = str(slot)
    # MUTATION: sync them all and test_a_write_waits_for_no_other_boards_remote is refused, or waits.
    here, rest = synced(workspace_id, slot=text, ask=claims), observed(workspace_id, but=text)
    writers = {**rest.writers, **here.writers}
    roots = {key: writer.worktree for key, writer in writers.items()}
    view = Synced(boards_store.workspace_boards(workspace_id, read_roots=roots), writers, here.stale, here.refused)
    return view, _view_board(view, text)


def send_unsent() -> None:
    """At a serve's start: push the edits the last one committed and did not get to send."""

    for workspace_id in (*boards_store.workspace_ids(), boards_store.PERSONAL_BOARD_ID):
        for writer in observed(workspace_id).writers.values():
            if writer.ahead():
                writer.send_soon()


def _view_board(view: Synced, slot: Any) -> Board:
    """The board ``slot`` names, bound here and readable."""

    board = boards_store.pick(view.boards, slot) if slot is not None else None
    if board is None or not board.bound_here:
        raise WorkRefused(Reason.SLOT_UNBOUND, str(slot))
    if board.key in view.refused:
        raise view.refused[board.key]
    if board.key not in view.writers:
        raise WorkRefused(Reason.NO_BRAIN, board.key)
    return board


def _create_target(workspace_id: str, slot: Any) -> tuple[Synced, Board]:
    """The named board, else the workspace's default board with a brain here, else the first by name — with the
    view of THAT board alone synced: a start never syncs (worktree add, fetch, reset) every bound board of the
    workspace to write one (RT-WORK-START-SYNCS-EVERY-BOARD). A candidate whose sync refuses yields to the next."""

    if slot is not None:
        view = synced(workspace_id, slot=slot, ask=False)
        return view, _view_board(view, slot)
    found = [b for b in map(worktree_brain, boards_store.preferred(boards_store.workspace_boards(workspace_id)))
             if b.bound_here and b.brain_dir]
    for candidate in [*(b for b in found if not b.is_default), *(b for b in found if b.is_default)]:
        view = synced(workspace_id, slot=candidate.slot, ask=False)
        if candidate.key in view.writers:
            return view, next(b for b in view.boards if b.key == candidate.key)
    raise WorkRefused(Reason.NO_BRAIN, "the workspace has no board with a brain on this machine")


def bind_task(action: Any) -> Any:
    """Pin a scheduled task's note (``action``, a ``RunTask``) once, at its arm (never on a tick or an idempotent join): the board ``slot``
    names, synced, resolves the task ID to its row. The scheduler is handed this
    (``serve_hooks.scheduler_hooks``)."""

    view = synced(action.workspace_id, slot=action.slot)
    board = _view_board(view, action.slot)
    row = boards_store.RowTargets(boards_store.board_rows(board)).resolve(action.slot, action.task_id)
    if row is None:
        raise WorkRefused(Reason.ROW_GONE, f"{action.slot}/{action.task_id}")
    return replace(action, note=row.ref.note)
