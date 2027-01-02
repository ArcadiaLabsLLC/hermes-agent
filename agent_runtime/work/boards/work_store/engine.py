"""Row turns: a claim on this machine starts its agent's turn at once; nothing ticks, nothing is recorded.

Owner rulings 2026-12-20 (``RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS``, "fold it,
keep cap"): board work keeps no run state and has no engine object. A row claimed
``**TAKEN <date> persona:<instance_id> on <machine>**`` (:func:`claimant`) is the whole run state: it is running
while the claimant's chat holds a queued or running Work turn, or a goal binding, naming the row (``persona_turn.live_runs``).
A claim or a schedule fire (:func:`fire_row`) calls :func:`start_row_turn`, which checks the start may go
(:func:`start_refusal`: the agent is available and on this machine, and the workspace's lane cap, read from the chat
queues), renders the row's brief and queues it on the agent's chat. The agent marks its own row with its row tool
(``boards.row_tool``); nothing writes an ending back. A row the agent never marks stays claimed, but for one whose
turn never reached its chat's owner (:func:`settle_runs`). A claim for an agent
on another machine is refused (``persona_unavailable``).

Receipts: ``work.run_start``.
"""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store import until_done
from agent_runtime.work.boards.work_store.board import RowTargets, board_rows, pick
from agent_runtime.work.boards.work_store.executor import (
    REPEATS_ORIGIN_KEY, WORKSPACE_ORIGIN_KEY, Assignment, Brief, GoalMode,
)
from agent_runtime.work.boards.work_store.grammar import Op, Row, RowRef, asks_owner
from agent_runtime.work.boards.work_store.persona_turn import LiveRun, live_runs
from agent_runtime.work.boards.work_store.queue_notes import brief_text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = [
    "DEFAULT_CAP",
    "claimant",
    "agent_runs",
    "default_cap",
    "fire_row",
    "home_scope",
    "settle_runs",
    "start_refusal",
    "start_row_turn",
]

DEFAULT_CAP = 4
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


def agent_runs(workspace_id: str) -> dict[str, int]:
    """The workspace's rows with a queued or running turn and its lane cap, counted from the chat queues now."""

    return {"running": sum(run.workspace_id == workspace_id for run in live_runs()), "cap": default_cap(workspace_id)}


def _live_run_of(ref: RowRef) -> LiveRun | None:
    return next((run for run in live_runs() if ref in run.rows), None)


def claimant(persona_instance_id: str, branch: str | None = None) -> str:
    """The ``who`` an agent's claim writes: ``persona:<id> on <machine>``, as a session lane's names its place, and
    ``at <branch>`` for a task's row: the batch lane's branch its turn works on (owner ruling 2026-12-21)."""

    place = f"persona:{persona_instance_id} on {_this_machine()}"
    return f"{place} at {branch}" if branch else place


def start_refusal(executor: Any, workspace_id: str, persona_instance_id: str) -> Reason | None:
    """What a start would meet, asked before a claim is written: the agent unavailable or on another machine
    (``executor.can_start``), else ``cap_reached`` when the workspace's rows with a queued or running turn fill
    its lane cap (counted from the chat queues now; nothing is stored)."""

    refusal = executor.can_start(persona_instance_id)
    # MUTATION: drop the cap arm and test_engine's "the lane cap holds" reddens.
    if refusal is None and (runs := agent_runs(workspace_id))["running"] >= runs["cap"]:
        return Reason.CAP_REACHED
    return refusal


def start_row_turn(executor: Any, workspace_id: str, row: Row, writer: Any, *, persona: str,
                   claim_request: str = "", goal_mode: GoalMode | str = GoalMode.NONE,
                   origin: Mapping[str, Any] | None = None, workdir: str | None = None,
                   chat_id: str | None = None) -> Any:
    """Start a claimed row's turn: check it may start, render the row's brief, queue it on the agent's chat.

    Claims (``store.claim``, a drop on the active column) and schedule fires (:func:`fire_row`) both call it.
    The run's request id is the claim's (or a fresh one) under the workspace's token, so a replayed claim
    converges on the one queued turn.
    """

    refusal = start_refusal(executor, workspace_id, persona)
    if refusal is not None:
        raise WorkRefused(refusal, persona)
    tail = _token(claim_request) if claim_request else os.urandom(4).hex()
    request_id = _run_request(workspace_id, row.ref, tail)
    body = brief_text(row, getattr(writer, "worktree", None))
    goal_mode = GoalMode(goal_mode)
    keeps_going = goal_mode is GoalMode.UNTIL_DONE
    # An until-done run is judged against the task's text and the tests its body names (owner ruling 2026-11-12).
    brief = Brief(title=row.title,
                  objective=until_done.objective(row.title, body) if keeps_going else body or row.title,
                  inputs=(row.raw, *(f"`{pointer}`" for pointer in row.pointers)), constraints=(_CONSTRAINT,),
                  tests=until_done.gate_commands(body) if keeps_going else ())
    assignment = Assignment((row.ref,), persona, brief, request_id, goal_mode=goal_mode, skills=row.skills,
                            chat_id=chat_id)
    run = executor.start_from(assignment, {**dict(origin or {}), WORKSPACE_ORIGIN_KEY: workspace_id}, workdir=workdir)
    receipts.emit("work.run_start", ref=asdict(row.ref), request_id=request_id, workspace_id=workspace_id,
                  persona_instance_id=persona, run_id=run.run_id)
    return run


def _run_request(workspace_id: str, ref: RowRef, tail: str) -> str:
    return f"{_token(workspace_id)}:{_token(ref.slot)}:{ref.id}:{tail}"


def settle_runs(sync: Callable[[str], Any] | None = None, workspaces: Callable[[], list[str]] | None = None) -> None:
    """The serve's pass over what rows' runs left on the session owner (``chat_turn.settle_lent_runs``): a row whose
    run never arrived is free again, unless somebody else's by now."""

    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.turn_requests import settle_lent_runs

    def release(note: dict[str, Any]) -> None:
        from agent_runtime.work.boards.work_store.writer import RowOp

        origin = note["origin"]
        for ref in filter(None, map(RowRef.of, origin["rows"])):
            try:
                _, row, writer = _find_row(ref, sync or _no_boards, workspaces or list,
                                           workspace_id=origin[WORKSPACE_ORIGIN_KEY])
            except WorkRefused as gone:
                if gone.reason is Reason.ROW_GONE:
                    continue
                raise
            if (row.taken is not None and row.taken.persona_instance_id == origin.get("persona_instance_id")
                    and _live_run_of(ref) is None):
                writer.apply(RowOp(row.ref, Op.RELEASE, row.taken.who, f"{origin['work']}:{os.urandom(4).hex()}", {}),
                             later=True)

    settle_lent_runs(AuthorityClient(), release)


def fire_row(executor: Any, ref: RowRef, persona: str, request_id: str, goal_mode: GoalMode,
             origin: Mapping[str, Any], *, workspace_id: str | None = None, repeats: bool = False, chat_id: str | None = None,
             sync: Callable[[str], Any] | None = None, workspaces: Callable[[], list[str]] | None = None) -> Any:
    """A schedule fire: the row is claimed for ``persona`` (unless it already holds it), then
    :func:`start_row_turn`. Refusals: ``row_gone``, ``already_taken`` (another claimant, or a live run of the
    row), ``task_not_ready`` (``data.waits_on_owner``) for a repeating schedule's row that asks the owner a
    question, and the start's own, asked before the claim is written. A repeating run is marked in its origin, so
    the row tool's ``done`` releases the row for the next fire. It works in the chat ``chat_id``. ``sync``/``workspaces`` are the serve's boards
    (``boards.serve_hooks.engine_hooks``); a phone has none, and a fire there finds no row."""

    workspace_id, row, writer = _find_row(ref, sync or _no_boards, workspaces or list, workspace_id=workspace_id)
    # MUTATION: drop this arm and test_engine's "a repeating schedule waits for the owner's answer" reddens.
    if repeats and asks_owner(row.status, row.status_body):
        raise WorkRefused(Reason.TASK_NOT_READY, "the task is waiting on your answer", data={"waits_on_owner": True})
    who = claimant(persona)
    if row.taken is not None and row.taken.place != who:
        raise WorkRefused(Reason.ALREADY_TAKEN, row.taken.who)
    live = _live_run_of(row.ref)
    if live is not None and live.request_id == _run_request(workspace_id, row.ref, _token(request_id)):
        # MUTATION: refuse it as taken and test_a_fire_whose_answer_is_lost is skipped, its schedule none the wiser.
        if live.arrived:
            return live  # this very fire, sent before its answer was lost
        raise WorkRefused(Reason.UNKNOWN, f"run {live.request_id} may still arrive")
    if live is not None:
        raise WorkRefused(Reason.ALREADY_TAKEN, f"run {live.request_id}", data={"live_run": live.run_id})
    refusal = start_refusal(executor, workspace_id, persona)
    if refusal is not None:
        raise WorkRefused(refusal, persona)
    from agent_runtime.turn_requests import LentRun
    from agent_runtime.work.boards.work_store.writer import RowOp

    free = row.taken is None
    if free:
        # A name of its own each time: the row may have been claimed for this fire before, and freed again.
        # MUTATION: name it "claim" alone and test_a_fire_whose_answer_is_lost's row stays free while its run works it.
        writer.apply(RowOp(row.ref, Op.CLAIM, who, f"{request_id}:claim-{os.urandom(2).hex()}", {}))
    run = start_row_turn(executor, workspace_id, row, writer, persona=persona, claim_request=request_id,
                         goal_mode=goal_mode, origin={**dict(origin), REPEATS_ORIGIN_KEY: repeats}, chat_id=chat_id)
    # MUTATION: keep it and test_a_fire_whose_answer_is_lost's row is taken with nobody working it.
    if free and isinstance(run, LentRun) and run.phase == "over":  # sent before its answer was lost, and done since
        writer.apply(RowOp(row.ref, Op.RELEASE, who, f"{request_id}:over-{os.urandom(2).hex()}", {}), later=True)
    return run


def _find_row(ref: RowRef, sync: Callable[[str], Any], workspaces: Callable[[], list[str]], *,
            workspace_id: str | None = None) -> tuple[str, Row, Any]:
    """Resolve before claiming. A scheduled assignment names no workspace, so prove uniqueness across them."""

    match = None
    for found in ([workspace_id] if workspace_id is not None else workspaces()):
        view = sync(found)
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


def _no_boards(workspace_id: str) -> Any:
    raise WorkRefused(Reason.SLOT_UNBOUND, f"no board sync was handed to this fire ({workspace_id})")


def _this_machine() -> str:
    from agent_runtime.work.boards.work_store.brain_skeleton import this_machine

    return this_machine()


def home_scope(home: Path | str | None) -> Any:
    """``process_home_scope(home)``, or nothing to bind when ``home`` is None."""

    if home is None:
        return contextlib.nullcontext()
    from agent_runtime.install_roots import process_home_scope

    return process_home_scope(home)
