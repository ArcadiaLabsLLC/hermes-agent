"""A batch is a task: land merges its lanes, approve gates and pushes, status is read (owner ruling 2026-12-21).

``batch_id`` is the task row's id; its lanes are the task's rows on the workspace board, each claimed like any
row. A lane's claim names its branch (``persona:<id> on <machine> at q/<task>/<row>``, ``engine.lane_branch``) and
its turn works in that branch's worktree beside the slot's clone. Nothing is stored for a batch: its lanes are the
``q/<task>/`` branches of each slot's clone (a closed row has left the board; its branch stays), its landing is
``land/<task>`` in one worktree per slot, and its last gate run is the receipt ``approve`` writes beside that.

* ``land`` merges the slot's default branch, then every lane branch ``--no-ff``, into the landing worktree; a
  conflict refuses ``push_contended`` (rebase that lane, land again), the merges before it kept.
* ``approve`` proves each landing HEAD fast-forwards the default branch and answers at once, ``APPROVING``: the gate
  runs as a one-shot for that call (one daemon thread, as a long tool call runs) in each slot's landing worktree
  (``gate.slot_gate``; a green receipt already naming that HEAD is reused), and every slot is pushed on green. The
  run's mark is ``gating.json`` beside the receipt, and it holds the machine's one landing slot (``one_landing``)
  until it ends; ``land`` holds it too.
* ``status`` folds the task's rows, the merge state and the receipts into the batch wire Eternia reads.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from typing import Any

from agent_runtime.work.boards.work_store.models import GateReceipt
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.batch.gate import GateRunner, require_green, slot_gate
from agent_runtime.work.boards.batch.lane_git import Clone, LaneGit, landing_branch, landing_site, lane_branch, worktree_beside

__layer__ = "lanes"
__all__ = ["approve", "land", "one_landing", "slot_gates", "status"]

logger = logging.getLogger(__name__)

#: The last gate run of one slot's landing, beside its worktree; the mark of a gate run going on now.
RECEIPT, GATING = "gate.json", "gating.json"
STARTED, READY_TO_LAND, AWAITING_APPROVAL, LANDED = "STARTED", "READY_TO_LAND", "AWAITING_APPROVAL", "LANDED"
APPROVING = "APPROVING"
_OFFERED = {"land": (READY_TO_LAND, AWAITING_APPROVAL), "approve": (AWAITING_APPROVAL,)}


@contextmanager
def one_landing(batch_id: str) -> Iterator[None]:
    """``locks.batch_landing_lock`` as a typed refusal: another landing holds this machine."""

    from agent_runtime.vocabulary import HarnessLockUnavailable
    from agent_runtime.store import batch_landing_lock

    try:
        with batch_landing_lock():
            yield
    except HarnessLockUnavailable as busy:
        raise WorkRefused(Reason.LANDING_IN_PROGRESS, f"{batch_id}: another landing holds this machine") from busy


def _landing_busy() -> bool:
    from agent_runtime.vocabulary import HarnessLockUnavailable
    from agent_runtime.store import batch_landing_lock

    try:
        with batch_landing_lock():
            return False
    except HarnessLockUnavailable:
        return True


def slot_gates(workspace_id: str) -> dict[str, tuple[str, ...] | None]:
    """Each board's landing gate (``gate.slot_gate``): declared, by toolchain kind, the default brain's no-op, or None."""

    from agent_runtime.work.boards.work_store.board import workspace_boards
    from agent_runtime.workspaces import resolve_slot

    def declared(board) -> dict | None:
        resolved = resolve_slot(workspace_id, board.slot)
        return resolved.declaration if resolved else None

    return {board.slot: slot_gate(declared(board), is_default=board.is_default) for board in workspace_boards(workspace_id)}


def _clones(workspace_id: str) -> list[tuple[str, Clone]]:
    from agent_runtime.work.boards.work_store.board import workspace_boards

    return [(b.slot, Clone(b.checkout, b.default_branch, b.local)) for b in workspace_boards(workspace_id)
            if b.checkout is not None and (b.checkout / ".git").exists()]


def _lanes(workspace_id: str, task_id: str, git: LaneGit) -> list[tuple[str, Clone, tuple[str, ...]]]:
    """``(slot, clone, lane row ids)`` for every slot holding a ``q/<task>/`` branch; ``batch_missing`` for none."""

    found = [(slot, clone, lanes) for slot, clone in _clones(workspace_id) if (lanes := git.lanes(clone.path, task_id))]
    if not found:
        raise WorkRefused(Reason.BATCH_MISSING, task_id)
    return found


def _receipt(clone: Clone, slot: str, task_id: str) -> GateReceipt | None:
    path = landing_site(clone, slot, task_id).scratch / RECEIPT
    return GateReceipt.from_wire(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None


def _batch(workspace_id: str, task_id: str, rows: dict[str, Any], gates: dict[str, Any], git: LaneGit) -> dict[str, Any]:
    slots = _lanes(workspace_id, task_id, git)
    pairs = [(clone, lane_branch(task_id, lane)) for _, clone, lanes in slots for lane in lanes]
    gating = [landing_site(clone, slot, task_id).scratch / GATING for slot, clone, _ in slots]
    if any(lane in rows for _, _, lanes in slots for lane in lanes):
        state = STARTED
    elif any(mark.is_file() for mark in gating) and _landing_busy():  # a mark no run holds was left by a dead serve
        state = APPROVING
    elif all(git.is_ancestor(clone.path, branch, clone.tip) for clone, branch in pairs):
        state = LANDED
    elif all(git.is_ancestor(clone.path, branch, landing_branch(task_id)) for clone, branch in pairs):
        state = AWAITING_APPROVAL
    else:
        state = READY_TO_LAND

    def lane_wire(clone: Clone, lane: str) -> dict[str, Any]:
        row = rows.get(lane)
        return {"id": lane, "kind": "work", "rows": [[row.ref.slot, row.ref.note, lane]] if row else [],
                "worktrees": [str(worktree_beside(clone.path, task_id, lane))], "heavy": False, "after": [], "gates": {},
                "persona": row.taken.persona_instance_id if row and row.taken else None}

    heads = [(slot, git.tip_of(clone.path, landing_branch(task_id))) for slot, clone, _ in slots]
    landed = " ".join(f"{slot}={sha}" for slot, sha in heads) if len(heads) > 1 else heads[0][1]
    receipts = [r for slot, clone, _ in slots if (r := _receipt(clone, slot, task_id))]
    return {"id": task_id, "state": state, "disposition": None,
            "lanes": [lane_wire(clone, lane) for _, clone, lanes in slots for lane in lanes],
            "landing": {"id": "LAND", "kind": "landing", "rows": [], "persona": None, "heavy": False,
                        "worktrees": [str(landing_site(clone, slot, task_id).worktree) for slot, clone, _ in slots],
                        "after": [lane for _, _, lanes in slots for lane in lanes],
                        "gates": {slot: None if gates.get(slot) is None else list(gates[slot]) for slot, _, _ in slots}},
            "landing_sha": landed if state == LANDED else None,
            "gate_receipts": [r.wire() for r in receipts],
            "offers": {verb: {"offered": state in states, "reason": None if state in states else
                              Reason.STATE_TRANSITION_INVALID.value, "detail": None if state in states else state}
                       for verb, states in _OFFERED.items()}}


def status(workspace_id: str, batch_id: str | None = None, *, git: LaneGit | None = None) -> dict[str, Any]:
    """Every batch of the workspace (each task with a lane branch), or the one ``batch_id`` names."""

    from agent_runtime.work.boards.sync import observed
    from agent_runtime.work.boards.work_store.board import board_rows

    git = git or LaneGit()
    ids = [batch_id] if batch_id else sorted({t for _, clone in _clones(workspace_id) for t in git.tasks(clone.path)})
    rows = {row.ref.id: row for board in observed(workspace_id).boards for row in board_rows(board)}
    gates = slot_gates(workspace_id)
    return {"batches": [_batch(workspace_id, task_id, rows, gates, git) for task_id in ids]}


def _offered(workspace_id: str, task_id: str, verb: str, git: LaneGit) -> dict[str, Any]:
    batch = status(workspace_id, task_id, git=git)["batches"][0]
    offer = batch["offers"][verb]
    if not offer["offered"]:
        raise WorkRefused(Reason(offer["reason"]), f"{task_id} is {offer['detail']}")
    return batch


def land(workspace_id: str, task_id: str, *, git: LaneGit | None = None) -> dict[str, Any]:
    git = git or LaneGit()
    with one_landing(task_id):
        _offered(workspace_id, task_id, "land", git)
        for slot, clone, lanes in _lanes(workspace_id, task_id, git):
            site = landing_site(clone, slot, task_id)
            git.fetch(clone)
            git.ensure(site)
            for ref in (clone.tip, *(lane_branch(task_id, lane) for lane in lanes)):
                if not git.merge(site.worktree, ref):
                    raise WorkRefused(Reason.PUSH_CONTENDED, f"{ref} does not merge into {site.branch}: rebase it, land again")
    return status(workspace_id, task_id, git=git)["batches"][0]


def _spawn(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="batch-approve", daemon=True).start()


def approve(workspace_id: str, task_id: str, *, git: LaneGit | None = None, runner: GateRunner | None = None,
            spawn: Callable[[Callable[[], None]], None] = _spawn) -> dict[str, Any]:
    """Check the landing and start its gate and push as a one-shot; the batch, ``APPROVING``, at once."""

    git = git or LaneGit()
    runner = runner or GateRunner(git=git)
    hold = ExitStack()
    hold.enter_context(one_landing(task_id))
    try:
        _offered(workspace_id, task_id, "approve", git)
        gates = slot_gates(workspace_id)
        sites = [landing_site(clone, slot, task_id) for slot, clone, _ in _lanes(workspace_id, task_id, git)]
        heads = {site.slot: git.check_ff(site) for site in sites}
        for site in sites:
            site.scratch.mkdir(parents=True, exist_ok=True)
            (site.scratch / GATING).write_text(json.dumps({"sha": heads[site.slot]}), encoding="utf-8")
    except BaseException:
        hold.close()
        raise

    def gate_and_push() -> None:
        with hold:
            try:
                receipts = []
                for site in sites:
                    kept = _receipt(site.clone, site.slot, task_id)
                    receipt = kept if kept and kept.green and kept.sha == heads[site.slot] else \
                        runner.run(site, gates.get(site.slot) or ())
                    (site.scratch / RECEIPT).write_text(json.dumps(receipt.wire()), encoding="utf-8")
                    receipts.append(receipt)
                require_green(receipts, heads, heads)
                for site in sites:
                    git.push_ff(site, heads[site.slot])
            except Exception:
                logger.warning("batch %s was not approved", task_id, exc_info=True)
            finally:
                for site in sites:
                    (site.scratch / GATING).unlink(missing_ok=True)

    spawn(gate_and_push)
    return status(workspace_id, task_id, git=git)["batches"][0]
