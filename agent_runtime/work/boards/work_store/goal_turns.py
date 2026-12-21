"""An ``UNTIL_DONE`` Work row sets its chat's goal; upstream's goal manager runs it (plan §2.2, §5; B3).

``PersonaTurnExecutor.start_from`` with ``goal_mode=UNTIL_DONE`` calls :func:`arm` before it queues the first turn: the
root's goal is set over upstream's ``GoalManager`` (``chat_goal.arm``) from the row's objective, acceptance and test
commands. Upstream judges each turn and sends the next until its gates and judge end the goal; the agent marks its
own row with its row tool.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.chat_turn import chat_goal
from agent_runtime.observability import receipts
from agent_runtime.work.boards.work_store.executor import Assignment
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["arm"]


def arm(root: str, a: Assignment, *, goals: Callable[[str], Any] = chat_goal.manager) -> None:
    """Set the root's goal for ``a``; a root already working a goal refuses ``executor_busy``."""

    if goals(root).is_active():
        raise WorkRefused(Reason.EXECUTOR_BUSY, f"chat root {root} already works a goal")
    gates = a.brief.tests if a.goal_gates else ()
    # MUTATION: drop ``max_turns`` and test_until_done_claim's "a run takes at most upstream's default passes" reddens.
    chat_goal.arm(root, a.brief.objective or a.brief.title, acceptance=a.brief.acceptance, gates=gates,
                  max_turns=chat_goal.MAX_PASSES, goals=goals)
    receipts.emit("work.goal_arm", root=root, request_id=a.request_id, gates=len(gates))

