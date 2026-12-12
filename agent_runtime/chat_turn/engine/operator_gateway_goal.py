"""The operator chat's goal on the turn engine: the gateway judges each turn, the operator lane settles it first.

Holds the latest turn on each chat root (``_last_turn``) and the turns waiting for the operator lane's settle
(``_unreleased``) with their waits; the chat goal's mark in its store (``_goal_mark``); :class:`EngineJudgedGoal` and
:func:`engine_judged_goals`, the goal source whose decision is the gateway judge's; :func:`release_turn`, the
operator lane's settle; and ``_mark_checking``, which lists a Work run's pass as checking before the judge runs.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn.engine.operator_gateway_records import _lock, _Turn

__layer__ = "lanes"
__all__ = ["JUDGE_WAIT_SECONDS", "RELEASE_WAIT_SECONDS", "EngineJudgedGoal", "engine_judged_goals", "release_turn"]

#: The latest turn on each chat root: the goal loop's decision about it is read from here.
_last_turn: dict[str, _Turn] = {}


#: How long a settle waits for the gateway's goal judge (a model call; ~3 minutes held on the QA fixture).
JUDGE_WAIT_SECONDS = 900.0
#: How long the gateway's turn waits for the operator lane to settle the turn before it judges anyway.
RELEASE_WAIT_SECONDS = 120.0
#: Turns waiting for the operator lane's settle, by client message id.
_unreleased: dict[str, _Turn] = {}


def _goal_mark(home: Path | None, key: str | None) -> tuple | None:
    """``(turns_used, last_turn_at, status, last_verdict, last_reason)`` of the chat goal on ``key``, read
    in the chat's store (``home``), where the gateway's judge writes it."""

    if not key:
        return None
    from hermes_cli.goals import load_goal

    from agent_runtime.install_roots import process_home_scope

    with contextlib.nullcontext() if home is None else process_home_scope(home):
        state = load_goal(key)
    if state is None:
        return None
    return (state.turns_used, state.last_turn_at, state.status, state.last_verdict, state.last_reason)


def _not_judged(status: Any) -> dict:
    return {"status": status, "should_continue": False, "continuation_prompt": None, "verdict": "waiting",
            "reason": "the turn engine did not judge this turn", "message": ""}


class EngineJudgedGoal:
    """A chat's goal whose judge is the turn engine's goal loop (one loop for every chat).

    Everything is the chat's goal (``chat_goal.manager``) except :meth:`evaluate_after_turn`, which
    asks nobody: it waits for the gateway to settle the chat's latest turn and answers the decision its
    judge left on the goal (``GoalState.last_verdict`` / ``status``), or a ``waiting`` decision when the
    judge did not run on that turn (a failed or stopped turn, no active goal).
    """

    def __init__(self, root: str) -> None:
        import agent_runtime.chat_turn.engine.chat_goal as chat_goal

        self._root = root
        self._goal = chat_goal.manager(root)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._goal, name)

    def evaluate_after_turn(self, last_response: str = "", **_ignored: Any) -> dict:
        with _lock:
            turn = _last_turn.get(self._root)
        status = getattr(getattr(self._goal, "state", None), "status", None)
        if turn is None:
            return _not_judged(status)
        turn.settled.wait(JUDGE_WAIT_SECONDS)
        after = _goal_mark(turn.home, getattr(turn.agent, "session_id", None))
        if after is None or turn.goal_before is None or after[:2] == turn.goal_before[:2]:
            return _not_judged(after[2] if after else status)
        _turns, _at, status, verdict, reason = after
        return {"status": status, "should_continue": status == "active" and verdict == "continue",
                "continuation_prompt": None, "verdict": verdict, "reason": reason, "message": reason or ""}


def engine_judged_goals(root: str) -> EngineJudgedGoal:
    """The goal source the operator's goal loop reads (``PersonaTurnExecutor``'s default)."""

    return EngineJudgedGoal(root)


def release_turn(client_message_id: str | None) -> None:
    """The operator lane settled the turn ``client_message_id``: the gateway may go on and judge it."""

    if not client_message_id:
        return
    with _lock:
        turn = _unreleased.pop(str(client_message_id), None)
    if turn is not None:
        turn.released.set()


def _mark_checking(turn: _Turn) -> None:
    """A Work run's pass that just ended is listed as checking before the gateway's judge is asked
    (``goal_turns._checked`` binds the same mark when the settle reads the decision)."""

    import time

    import agent_runtime.chat_turn.engine.chat_goal as chat_goal

    root = turn.execution.request.root_chat_session_id
    bound = chat_goal.binding(root) if root else None
    if bound is not None and not bound.stopping:
        chat_goal.bind(bound.advanced(checking_since=time.time()))
