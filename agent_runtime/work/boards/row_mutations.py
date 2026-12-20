"""Prepare exact edits after writer admission. A reviewed card drop is one Git commit."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from agent_runtime.work.boards.assignee import _instance_exists
from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_facts import RowIndex
from agent_runtime.work.boards.row_policy import ref_wire
from agent_runtime.work.boards.wire import _now, _task, project
from agent_runtime.work.boards.work_store.board import RowTargets, board_rows
from agent_runtime.work.boards.work_store.grammar import Op, RowRef, Status, STARTABLE, local_day
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.writer import RowOp

__layer__ = "stores"


def intent(params, action):
    return fingerprint([action, params.get("_principal"), {k: v for k, v in params.items() if not k.startswith("_")}])


def reviewed(scope, params, original, action, view):
    index = RowIndex(scope, view, params, live=False)
    if index.refused or view.refused:
        raise WorkRefused(Reason.BOARD_STALE)
    ref = original.ref
    row = RowTargets(index.rows).resolve(ref.slot, ref.id, note=ref.note)
    if row is None or row.raw != original.raw:
        raise WorkRefused(Reason.ROW_CHANGED)
    children = index.children_here(row)
    if "guard" in params:
        if (params.get("note") != row.ref.note or
                text(params["guard"]) != index.authority.guard(row, children)):
            raise WorkRefused(Reason.ROW_CHANGED)
    refusal = index.authority.refusal(row, action)
    if refusal:
        if action == Op.ANSWER and refusal == Reason.ACTION_NOT_OFFERED:
            raise WorkRefused(Reason.INVALID, "the row is not an owner decision")
        detail = row.taken.who if row.taken and refusal in (Reason.ALREADY_TAKEN, Reason.NOT_CLAIMANT) else row.ref.id
        raise WorkRefused(refusal, detail)
    return index, row, children


def _drop_steps(target, column, params, actor, request):
    if column == "active":
        instance = text(params.get("persona_instance_id"))
        _instance_exists(instance)
        from agent_runtime.work.boards.work_store.engine import claimant

        return [RowOp(target.ref, Op.CLAIM, claimant(instance), request)]
    steps = []
    if column == "needs_you":
        question = text(params.get("question"), maximum=900).strip()
        if " · " in question:
            raise WorkRefused(Reason.INVALID)
        status = f"DECISION {local_day(_now())}: {question}"
    elif target.status not in STARTABLE:
        status = f"READY {local_day(_now())}"
    else:
        status = None
    if status:
        steps.append(RowOp(target.ref, Op.SET_STATUS, actor, request, {"status": status}))
    if target.taken:
        steps.append(RowOp(target.ref, Op.RELEASE, actor, request))
    return steps


def drop(scope, params, actor, view, board, *, context):
    writer = view.writers[board.key]
    if any(key in params for key in ("to", "reason", "who", "status")):
        raise WorkRefused(Reason.INVALID)

    ref = RowRef(board.slot, text(params.get("note"), maximum=1024), text(params.get("task_id")))
    request = text(params.get("request_id"))
    revision = text(params.get("revision"))
    drop_id = text(params.get("drop_id"))
    text(params.get("guard"))

    def prepare():
        row = RowTargets(board_rows(board)).resolve(ref.slot, ref.id, note=ref.note)
        if row is None:
            raise WorkRefused(Reason.ROW_GONE)
        index, current, children = reviewed(scope, params, row, "move", view)
        if revision not in (project(current, writer, context=context)["revision"],
                            project(current, writer, context=context, detail=True)["revision"]):
            raise WorkRefused(Reason.ROW_CHANGED)
        for choice, targets in index.authority.drops(current, children):
            if choice["drop_id"] == drop_id:
                expected = {"none": set(), "question": {"question"}, "persona": {"persona_instance_id"}}
                if expected[choice["input"]] != {"question", "persona_instance_id"}.intersection(params):
                    raise WorkRefused(Reason.INVALID)
                if choice["column"] == "active":
                    # A drop on the active column is a claim: its start is asked before anything is written.
                    _refuse_a_start(_executor(params), scope.workspace_id, text(params.get("persona_instance_id")))
                return [step for r in targets for step in _drop_steps(r, choice["column"], params, actor, request)]
        raise WorkRefused(Reason.DROP_NOT_ALLOWED)

    op = RowOp(ref, Op.SET_STATUS, actor, request, review=prepare, intent=intent(params, "drop"))
    receipt = writer.apply(op)
    if "persona_instance_id" in params:
        start_claimed(_executor(params), scope.workspace_id, writer, list(receipt.affected) or [ref],
                      persona=text(params.get("persona_instance_id")), goal_mode="none", claim_request=request)
    return {"task": _task(writer, ref, context), "receipt": receipt.wire(), "unchanged": False,
            "affected": [ref_wire(scope, ref) for ref in receipt.affected]}


def _executor(params: Mapping[str, Any]) -> Any:
    executor = params.get("_executor")
    if executor is None:
        raise WorkRefused(Reason.DOOR_UNBOUND, "no Work executor is bound here; a claim starts its turn in the serve")
    return executor


def _refuse_a_start(executor: Any, workspace_id: str, instance: str) -> None:
    from agent_runtime.work.boards.work_store.engine import start_refusal

    # MUTATION: drop this check and test_work_service's "a refused start leaves the row untouched" reddens.
    refusal = start_refusal(executor, workspace_id, instance)
    if refusal is not None:
        raise WorkRefused(refusal, instance)


def start_claimed(executor: Any, workspace_id: str, writer: Any, refs: list[RowRef], *, persona: str,
                  goal_mode: str, claim_request: str) -> None:
    """Start the turn of each row just claimed for ``persona`` (``engine.start_row_turn``), read from the writer's
    worktree; a start refused after the write releases that row (the claim never stands without its turn)."""

    from agent_runtime.work.boards.work_store.engine import start_row_turn
    from agent_runtime.work.boards.work_store.executor import GoalMode

    targets = RowTargets(board_rows(replace(writer.board, read_root=writer.worktree)))
    for ref in refs:
        row = targets.resolve(ref.slot, ref.id, note=ref.note)
        if row is None or row.taken is None or row.taken.persona_instance_id != persona:
            continue
        try:
            start_row_turn(executor, workspace_id, row, writer, persona=persona,
                           claim_request=f"{claim_request}:{ref.id}" if len(refs) > 1 else claim_request,
                           goal_mode=GoalMode(goal_mode))
        except WorkRefused:
            writer.apply(RowOp(ref, Op.RELEASE, row.taken.who, f"{claim_request}:{ref.id}:unstarted", {}))
            raise
