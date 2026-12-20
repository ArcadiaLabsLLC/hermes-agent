"""Review the exact manifest and execution evidence. Release only retires an abandoned wave."""
from __future__ import annotations

from agent_runtime.work.boards.batch.machine import BatchState, LaneState, offer_wire
from agent_runtime.work.boards.model import WorkScope, text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_policy import ref_wire
from agent_runtime.work.boards.work_store.executor import RunStatus
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"


def _recovery_refusal(batch, mine, pending, unresolved, executions):
    if not mine:
        return Reason.NOT_OWNER_MACHINE
    if batch.state is not BatchState.STARTED:
        return Reason.STATE_TRANSITION_INVALID
    lanes = (*batch.lanes, batch.landing)
    if batch.landing_attempt or batch.landing.state is not LaneState.PLANNED or batch.landing.run_id:
        return Reason.BATCH_HAS_WORK
    if any(lane.commits or lane.done_rows for lane in lanes):
        return Reason.BATCH_HAS_WORK
    if pending or not batch.lanes or any(lane.state is not LaneState.STOPPED for lane in batch.lanes):
        return Reason.BATCH_NOT_QUIESCENT
    if any(state not in (RunStatus.STOPPED, RunStatus.SETTLED) for state in executions.values()):
        return Reason.BATCH_NOT_QUIESCENT
    if unresolved:
        return Reason.BATCH_CLAIMS_UNRESOLVED
    return None


def review(batch, wire, rows, machine, manifest, principal, install):
    workspace = WorkScope(install, batch.workspace_id)
    pending, unresolved, scope, marks = [], [], [], []
    executions = {}
    for lane, item in zip((*batch.lanes, batch.landing), (*wire["lanes"], wire["landing"]), strict=True):
        if lane.stop_requested:
            pending.append(lane.id)
        if lane.run_id:
            executions[lane.id] = item["execution"]
        refs = tuple(dict.fromkeys((*lane.lane.rows, *lane.rows)))
        scope.append({"lane": lane.id, "rows": [ref_wire(workspace, r) for r in refs], "run_id": lane.run_id or None})
        for ref in refs:
            row = rows.get(ref)
            marks.append([ref.items(), row.raw if row else None, row.taken.who if row and row.taken else None])
            if row is None or row.taken or row.defects:
                unresolved.append({"ref": ref_wire(workspace, ref),
                                   "reason": Reason.ROW_GONE if row is None else
                                   Reason.GRAMMAR_INVALID if row.defects else Reason.ALREADY_TAKEN})
    reason = _recovery_refusal(batch, batch.owner_machine == machine, pending, unresolved, executions)
    wire["offers"]["release"] = offer_wire(WorkRefused(reason) if reason else None)
    if not reason:
        wire["offers"]["abort"] = offer_wire(WorkRefused(Reason.STATE_TRANSITION_INVALID))
    return {**wire, "scope": scope, "pending_stops": pending, "unresolved": unresolved,
            "disposition": batch.disposition,
            "review_id": fingerprint([principal, install, batch.workspace_id, manifest, marks, executions])}


def reviewed_action(dispatcher, workspace, params, *, release):
    from agent_runtime.work.boards.links import account

    account(params)
    batch_id = text(params.get("batch_id"), maximum=64)
    requested = text(params.get("review_id"))
    request = text(params.get("request_id"), maximum=120)
    lane = params.get("lane")
    if release and "lane" in params:
        raise WorkRefused(Reason.INVALID)
    principal, install = params["_principal"], params["install_id"]

    def read():
        batches = dispatcher.status(workspace, batch_id, principal=principal, install=install)["batches"]
        if len(batches) != 1:
            raise WorkRefused(Reason.BATCH_SCOPE_CHANGED)
        return batches[0]

    current = read()
    request_key = fingerprint([principal, request, batch_id])
    key = request_key + "." + fingerprint([requested, release, lane])
    if current["disposition"] == "released":
        saved = dispatcher.load(workspace, batch_id).release_key
        if saved == key:
            return {"batch": current}
        if saved.startswith(request_key + "."):
            raise WorkRefused(Reason.CONFLICT)
    if current["review_id"] != requested:
        raise WorkRefused(Reason.BATCH_SCOPE_CHANGED)
    if lane is None:
        action = current["offers"]["release" if release else "abort"]
        if not action["offered"]:
            raise WorkRefused(Reason(action["reason"]), action["detail"] or "")
    if release:
        line = dispatcher._batch_line(BatchState.ABORTED, {"disposition": "released", "release_key": key})
        dispatcher.manifests.append(workspace, batch_id, [line], f"{batch_id}:release:{fingerprint(key)}",
                                    verify=lambda: _verify(read(), requested))
    else:
        dispatcher.stop(workspace, batch_id, None if lane is None else text(lane))
    return {"batch": read()}


def _verify(current, requested):
    if current["review_id"] != requested or not current["offers"]["release"]["offered"]:
        raise WorkRefused(Reason.BATCH_SCOPE_CHANGED)
