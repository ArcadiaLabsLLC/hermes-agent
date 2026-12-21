"""An ``UNTIL_DONE`` Work row sets its chat's goal; upstream's goal manager runs it (plan §2.2, §5; B3).

``PersonaTurnExecutor.start`` with ``goal_mode=UNTIL_DONE`` calls :func:`arm` before it queues the first turn: the
root's goal is set over upstream's ``GoalManager`` (``chat_goal.arm``) from the row's objective, acceptance and test
commands. Upstream judges each turn and sends the next until its gates and judge end the goal; the agent marks its
own row with its row tool. :func:`out_of_time_ending` is a batch lane's ending for a turn that ran out of time.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.chat_turn import chat_goal
from agent_runtime.chat_turn import outcome_from_payload
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.executor import CAUSE_OUT_OF_TIME, Assignment, RowEnding, Verdict
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["arm", "out_of_time_ending"]


def arm(root: str, a: Assignment, *, goals: Callable[[str], Any] = chat_goal.manager) -> None:
    """Set the root's goal for ``a``; a root already working a goal refuses ``executor_busy``."""

    if goals(root).is_active():
        raise WorkRefused(Reason.EXECUTOR_BUSY, f"chat root {root} already works a goal")
    gates = a.brief.tests if a.goal_gates else ()
    # MUTATION: drop ``max_turns`` and test_until_done_claim's "a run takes at most upstream's default passes" reddens.
    chat_goal.arm(root, a.brief.objective or a.brief.title, acceptance=a.brief.acceptance, gates=gates,
                  max_turns=chat_goal.MAX_PASSES, goals=goals)
    receipts.emit("work.goal_arm", root=root, request_id=a.request_id, gates=len(gates))


def out_of_time_ending(payload: dict | None) -> RowEnding | None:
    """The ending of a run whose turn ended on its time budget; None when the turn did not.

    A turn that ran out of wall clock either settles ``chat_turn_budget_exhausted`` (the hard wall: no
    reply) or lands a checkpoint reply flagged ``budget_exhausted`` — and a checkpoint reply reports what
    is still in flight, so it rarely carries a ``work_report``. Either way the run did not fail for want
    of a report: it ran out of time, and the ending says so (:data:`executor.CAUSE_OUT_OF_TIME`).
    """

    from agent_runtime.chat_turn import ChatErrorKind

    data = payload if isinstance(payload, dict) else {}
    hard_wall = outcome_from_payload(data).refusal_class == ChatErrorKind.CHAT_TURN_BUDGET_EXHAUSTED.value
    if not hard_wall and data.get("budget_exhausted") is not True:
        return None
    block = data.get("wall_budget")
    total = block.get("total_seconds") if isinstance(block, dict) else None
    budget = f"{total:g} s time budget" if isinstance(total, (int, float)) and not isinstance(total, bool) else "time budget"
    return RowEnding(Verdict.FAILED, reason=f"the turn used its {budget} before it reported", cause=CAUSE_OUT_OF_TIME)
