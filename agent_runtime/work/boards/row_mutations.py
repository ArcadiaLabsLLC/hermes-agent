"""Prepare exact edits after writer admission. A reviewed card drop is one Git commit."""
from __future__ import annotations

from agent_runtime.work.boards.assignee import _instance_exists
from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_facts import RowIndex
from agent_runtime.work.boards.row_policy import ref_wire
from agent_runtime.work.boards.wire import _now, _task, project
from agent_runtime.work.boards.work_store.board import RowTargets, board_rows
from agent_runtime.work.boards.work_store.grammar import Op, Status, STARTABLE, local_day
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
        return [RowOp(target.ref, Op.CLAIM, "persona:" + instance, request)]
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
    from agent_runtime.work.boards.work_store.grammar import RowRef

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
                return [step for r in targets for step in _drop_steps(r, choice["column"], params, actor, request)]
        raise WorkRefused(Reason.DROP_NOT_ALLOWED)

    op = RowOp(ref, Op.SET_STATUS, actor, request, review=prepare, intent=intent(params, "drop"))
    receipt = writer.apply(op)
    if not receipt.replayed and "persona_instance_id" not in params:
        from agent_runtime.work.boards.work_store import until_done
        for affected in receipt.affected:
            until_done.forget(scope.workspace_id, affected)
    return {"task": _task(writer, ref, context), "receipt": receipt.wire(), "unchanged": False,
            "affected": [ref_wire(scope, ref) for ref in receipt.affected]}
