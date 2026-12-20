"""One decision for Work offers and admitted edits. Columns are views, never status words."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.work_store.grammar import Claim, Op, Row, Status, STARTABLE, asks_owner
from agent_runtime.work.boards.work_store.models import OPERATOR
from agent_runtime.work.boards.work_store.reasons import Reason
from agent_runtime.work.boards.work_store.tasks import waits_on_owner

__layer__ = "policy"

DESTINATIONS = {"queued": "none", "active": "persona", "needs_you": "question"}
ACTIONS = ("open", "copy_reference", "ask_agent", "claim", "claim_until_done", "release", "assign",
           "edit", "answer", "set_status", "move", "done", "close", "lend_skills", "select_for_wave",
           "stop", "run_again")
HISTORY = {"DONE": "done", "CLOSED": "closed_by_owner", "REFUTED": "refuted"}


def offer(reason=None):
    return {"offered": reason is None, "reason": reason, "detail": None}


def ref_wire(scope, ref):
    return {"install_id": scope.install, "owner": scope.owner, "slot": ref.slot,
            "note": ref.note, "task_id": ref.id}


def placement(row, active):
    if row.outcome:
        return HISTORY[row.outcome.kind.value], None
    if row.defects or row.status is None:
        return None, "defect"
    if active:
        return "active", None
    if row.status in STARTABLE:
        return "queued", None
    if waits_on_owner(row):
        return "needs_you", None
    return None, "deferred" if row.status is Status.DEFERRED else "blocked_on_other_work"


@dataclass(frozen=True)
class Authority:
    principal: str
    actor: str
    board_kind: str
    stale: bool = False
    held: frozenset = frozenset()
    bindings: dict = field(default_factory=dict)
    parked: frozenset = frozenset()

    def guard(self, row, children):
        return fingerprint([self.principal, self.board_kind, self.bindings.get(row.ref.slot),
                            [(r.ref.items(), r.raw, r.ref in self.held) for r in (row, *children)]])

    def refusal(self, row, action):
        if action in ("open", "copy_reference"):
            return None
        if row.outcome:
            return Reason.ROW_ARCHIVED
        if self.stale:
            return Reason.BOARD_STALE
        if row.defects or row.status is None:
            return Reason.GRAMMAR_INVALID
        if action in ("ask_agent", "stop", "run_again"):
            return None
        if row.ref in self.held:
            return Reason.BATCH_OWNS_ROW
        return self._mutation_refusal(row, action)

    def _mutation_refusal(self, row, action):
        if action in (Op.CLAIM, "claim_until_done", "select_for_wave"):
            if row.taken:
                return Reason.ALREADY_TAKEN
            if row.status not in STARTABLE or row.ref in self.parked:
                return Reason.TASK_NOT_READY
            if action == "select_for_wave" and row.status is not Status.READY:
                return Reason.TASK_NOT_READY
        if row.taken and self.actor != OPERATOR and Claim("", self.actor).claimant != row.taken.claimant:
            return Reason.NOT_CLAIMANT
        taken = Reason.ALREADY_TAKEN if row.taken else None
        return {Op.ASSIGN: taken, Op.EDIT: taken,
                Op.RELEASE: None if row.taken else Reason.NOT_CLAIMANT,
                Op.ANSWER: None if asks_owner(row.status, row.status_body) else Reason.ACTION_NOT_OFFERED}.get(action)

    def targets(self, row, children, column):
        if self.refusal(row, "move"):
            return []
        candidates = children if row.task and children else [row]
        result = []
        for item in candidates:
            current, _ = placement(item, bool(item.taken or item.ref in self.held))
            if current is None or current == column or (item.taken and not item.taken.persona_instance_id):
                continue
            if column == "active" and item is not row and item.status is not Status.READY:
                continue
            if not self.refusal(item, "claim" if column == "active" else "move"):
                result.append(item)
        return result

    def drops(self, row, children):
        guard = self.guard(row, children)
        for column, required in DESTINATIONS.items():
            targets = self.targets(row, children, column)
            reason = None if targets else self.refusal(row, "move") or Reason.DROP_NOT_ALLOWED
            token = fingerprint([guard, column, [r.ref.items() for r in targets]]) if targets else None
            yield {"column": column, "offer": offer(reason), "target_count": len(targets),
                   "input": required, "drop_id": token}, targets

    def facts(self, scope, row: Row, children, *, archived, complete, runs, verified, today: date):
        closed = [r for r in archived if r.outcome]
        here = [r for r in children if r.ref.slot == row.ref.slot]
        active = [r for r in (row, *children) if r.taken or r.ref in self.held]
        held = min((r for r in active if r.taken), key=lambda r: r.taken.date, default=None)
        column, off = placement(row, bool(active))
        if column == "queued" and row.group and row.ref in self.parked:
            column, off = None, "blocked_on_other_work"
        progress = None
        if row.task:
            startable = [r for r in children if not self.refusal(r, "claim")]
            progress = {"done": len(closed), "total": len(children) + len(closed),
                        "waiting": sum(r.status not in STARTABLE and not r.taken for r in children),
                        "elsewhere": len(children) - len(here), "complete": complete,
                        "next": ref_wire(scope, startable[0].ref) if startable and complete else None}
        decisions = {key: offer(self.refusal(row, key)) for key in ACTIONS}
        drops = list(self.drops(row, here))
        if not any(targets for _, targets in drops) and decisions["move"]["offered"]:
            decisions["move"] = offer(Reason.DROP_NOT_ALLOWED)
        if scope.kind == "personal":
            decisions["select_for_wave"] = offer(Reason.ACTION_NOT_OFFERED)
        for key, op in (("stop", "cancel"), ("run_again", "restart")):
            if decisions[key]["offered"] and not any(run[op]["offered"] for run in runs):
                decisions[key] = offer(Reason.RESTART_UNSUPPORTED if runs and op == "restart" else Reason.RUN_UNVERIFIED)
        question = None
        if waits_on_owner(row):
            question = {"text": row.status_body, "recommend": row.recommend,
                        "answerable": decisions["answer"]["offered"]}
        holder = None
        if held:
            try:
                age = (today - date.fromisoformat(held.taken.date)).days
            except ValueError:
                age = 0
            holder = {"ref": ref_wire(scope, held.ref), "who": held.taken.who, "date": held.taken.date,
                      "stale": age > 2}
        return {"kind": "task" if row.task else "subtask" if row.group else "row", "ref": ref_wire(scope, row.ref),
                "guard": None if row.outcome or self.stale else self.guard(row, here),
                "column": column, "off_board": off, "progress": progress, "holder": holder,
                "hosts": list(row.requires), "question": question, "offers": decisions,
                "drops": [item for item, _ in drops], "runs": runs, "runs_complete": verified}
