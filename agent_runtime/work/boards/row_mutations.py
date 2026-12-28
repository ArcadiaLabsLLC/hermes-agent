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
from agent_runtime.work.boards.work_store.grammar import Op, RowRef, STARTABLE, local_day
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.writer import RowOp

__layer__ = "stores"


def intent(params, action):
    return fingerprint([action, params.get("_principal"), {k: v for k, v in params.items() if not k.startswith("_")}])


def reviewed(scope, params, original, action, view):
    index = RowIndex(scope, view, params, live=False)
    # An edit is taken on what is held while the remote is silent; a claim asks the remote itself.
    index.authority = replace(index.authority, stale=frozenset())
    ref = original.ref
    if ref.slot in {*index.refused, *view.refused}:
        raise WorkRefused(Reason.BOARD_STALE)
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


def _drop_steps(workspace_id, target, column, params, actor, request):
    if column == "active":
        from agent_runtime.work.boards.listing import lane_branch_of

        instance = text(params.get("persona_instance_id"))
        _instance_exists(instance, params.get("_reads"))
        return [RowOp(target.ref, Op.CLAIM, _turns(params).claimant(instance, lane_branch_of(workspace_id, target)),
                      request)]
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
                    instance = text(params.get("persona_instance_id"))
                    _instance_exists(instance, params.get("_reads"))
                    _refuse_a_start(_turns(params), scope.workspace_id, instance)
                return [step for r in targets for step in _drop_steps(scope.workspace_id, r, choice["column"], params, actor, request)]
        raise WorkRefused(Reason.DROP_NOT_ALLOWED)

    op = RowOp(ref, Op.SET_STATUS, actor, request, review=prepare, intent=intent(params, "drop"))
    claims = "persona_instance_id" in params
    receipt = writer.apply(op, later=not claims)
    if claims:
        start_claimed(_turns(params), scope.workspace_id, writer, list(receipt.affected) or [ref],
                      persona=text(params.get("persona_instance_id")), goal_mode="none", claim_request=request)
    return {"task": _task(writer, ref, context), "receipt": receipt.wire(), "unchanged": False,
            "affected": [ref_wire(scope, ref) for ref in receipt.affected]}


def _turns(params: Mapping[str, Any]) -> Any:
    """The serve's row turns (``service.row_turns``: ``claimant``, ``refusal``, ``start``), handed in by the call."""

    turns = params.get("_turns")
    if turns is None:
        raise WorkRefused(Reason.DOOR_UNBOUND, "no Work executor is bound here; a claim starts its turn in the serve")
    return turns


def _refuse_a_start(turns: Any, workspace_id: str, instance: str) -> None:
    # MUTATION: drop this check and test_work_service's "a refused start leaves the row untouched" reddens.
    refusal = turns.refusal(workspace_id, instance)
    if refusal is not None:
        raise WorkRefused(refusal, instance)


def start_claimed(turns: Any, workspace_id: str, writer: Any, refs: list[RowRef], *, persona: str,
                  goal_mode: str, claim_request: str) -> None:
    """Start the turn of each row just claimed for ``persona`` (``engine.start_row_turn``), read from the writer's
    worktree; a start refused after the write releases that row (the claim never stands without its turn). One that
    may have gone out (``work_outcome_unknown``) keeps it until the serve knows (``engine.settle_runs``)."""

    targets = RowTargets(board_rows(replace(writer.board, read_root=writer.worktree)))
    for ref in refs:
        row = targets.resolve(ref.slot, ref.id, note=ref.note)
        if row is None or row.taken is None or row.taken.persona_instance_id != persona:
            continue
        try:
            turns.start(workspace_id, row, writer, persona=persona,
                           claim_request=f"{claim_request}:{ref.id}" if len(refs) > 1 else claim_request,
                           goal_mode=goal_mode)
        except WorkRefused as refusal:
            # MUTATION: release on every refusal and test_a_row_whose_start_is_not_known's second claim gets the row too.
            if refusal.reason is Reason.UNKNOWN:
                raise
            writer.apply(RowOp(ref, Op.RELEASE, row.taken.who, f"{claim_request}:{ref.id}:unstarted", {}), later=True)
            raise
