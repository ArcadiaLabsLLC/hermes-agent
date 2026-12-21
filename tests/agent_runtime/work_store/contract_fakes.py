"""In-memory fakes of the EXECUTOR contract (plan §2, stage B1) and of upstream's goal manager.

Tests drive these instead of the chat runner. Each method has
the contract's exact signature (``test_contracts.py::test_fakes_and_production_match_the_contracts``)
and refuses with the contract's typed reasons.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from agent_runtime.work import (
    Assignment, ExecutorKind, Outcome, Run, RunStatus, StopReason,
)
from agent_runtime.work import Reason, WorkRefused

DATE = "2026-10-18"


class FakeExecutor:
    """Runs nothing: ``start`` queues, ``settle`` (the test's hand) reports an outcome."""

    kind = ExecutorKind.PERSONA_TURN

    def __init__(self, *, refuse: Reason | None = None) -> None:
        self.refuse = refuse
        self.runs: dict[str, Run] = {}
        self.statuses: dict[str, RunStatus] = {}
        self._callback: Callable[[Run, Outcome], None] | None = None

    def can_start(self, a: Assignment) -> Reason | None:
        return self.refuse

    def start(self, a: Assignment) -> Run:
        if self.refuse is not None:
            raise WorkRefused(self.refuse, a.persona_instance_id)
        run = self.runs.setdefault(a.request_id, Run(f"run-{a.request_id}", a.request_id, a, "root", "cmid", DATE,
                                                     RunStatus.QUEUED))
        self.statuses.setdefault(run.run_id, RunStatus.QUEUED)
        return run

    def status(self, run_id: str) -> RunStatus:
        return self.statuses.get(run_id, RunStatus.STOPPED)

    def stop(self, run_id: str, reason: StopReason) -> dict[str, Any]:
        stopped = self.statuses.get(run_id) is RunStatus.QUEUED
        self.statuses[run_id] = RunStatus.STOPPED if stopped else self.statuses.get(run_id, RunStatus.STOPPED)
        return {"kind": "work.exec_stop", "run_id": run_id, "reason": reason.value, "stopped": stopped}

    def on_settle(self, cb: Callable[[Run, Outcome], None]) -> None:
        self._callback = cb

    def settle(self, request_id: str, outcome: Outcome) -> None:
        run = self.runs[request_id]
        self.statuses[run.run_id] = RunStatus.SETTLED
        if self._callback is not None:
            self._callback(run, outcome)


class FakeGoal:
    """One root's goal with upstream ``GoalManager``'s surface; decisions are scripted by the test."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.state: Any = None
        self.gates: list[str] = []
        self.decisions: list[dict[str, Any]] = []
        self.evaluated: list[tuple[str, bool]] = []

    def set(self, goal: str, *, max_turns: int | None = None, contract: Any = None) -> Any:
        self.state = SimpleNamespace(goal=goal, status="active", contract=contract, max_turns=max_turns,
                                     paused_reason=None)
        self.gates = []
        return self.state

    def add_gate(self, command: str) -> None:
        self.gates.append(command)

    def is_active(self) -> bool:
        return self.state is not None and self.state.status == "active"

    def has_goal(self) -> bool:
        return self.state is not None and self.state.status in {"active", "paused"}

    def pause(self, reason: str = "user-paused") -> Any:
        self.state.status, self.state.paused_reason = "paused", reason
        return self.state

    def evaluate_after_turn(self, last_response: str, *, user_initiated: bool = True) -> dict[str, Any]:
        self.evaluated.append((last_response, user_initiated))
        decision = self.decisions.pop(0)
        if decision.get("verdict") == "done":
            self.state.status = "done"
        return decision

    def next_continuation_prompt(self) -> str:
        return f"[Continuing toward your standing goal]\nGoal: {self.state.goal}"


class FakeGoals:
    """``goals(session_id)`` → that root's one :class:`FakeGoal` (the executor's ``goals`` seam)."""

    def __init__(self) -> None:
        self.by_root: dict[str, FakeGoal] = {}

    def __call__(self, session_id: str) -> FakeGoal:
        return self.by_root.setdefault(session_id, FakeGoal(session_id))


def decision(verdict: str, *, go_on: bool = False, reason: str = "judge said so") -> dict[str, Any]:
    prompt = "continue please" if go_on else None
    return {"status": "active" if go_on else verdict, "should_continue": go_on, "continuation_prompt": prompt,
            "verdict": verdict, "reason": reason, "message": reason}
