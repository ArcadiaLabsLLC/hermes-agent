"""What a Work run says about a chat turn that is one of its passes, asked by Stop and by the execution status.

An ``UNTIL_DONE`` Work run sends its passes as chat turns. The conversation's Stop (``turn_stop.stop_turn``) must
end the run a pass belongs to, and the execution status (``operator_execution.execution_status``) must say
"stop requested" for a pass whose run was told to stop. Both answers are the run's (``work_store.goal_turns``),
which sits above the chat turn: the process start binds them here (``install_harness_globals``), so the turn
asks without importing Work. Unbound (a process that runs no Work engine), no turn is a pass of any run.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

__all__ = ["bind_run_passes", "run_pass_stopping", "stop_run_pass"]


class _RunPasses:
    """The run's two answers about a pass, bound once per process at its start."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        #: ``goal_turns.stop_from_conversation(root, turn_id)``: marks the run stopping; ``(binding, running)``
        #: when the turn is a pass of a run, else None.
        self.stop: Callable[[str, str], tuple[Any, bool] | None] | None = None
        #: ``goal_turns.stopping_pass(root, turn_id)``: the turn is a pass of a run told to stop.
        self.stopping: Callable[[str, str], bool] | None = None


_PASSES = _RunPasses()
register_process_state(__name__, _PASSES.reset, holds=("_PASSES",))


def bind_run_passes(*, stop: Callable[[str, str], tuple[Any, bool] | None],
                    stopping: Callable[[str, str], bool]) -> None:
    """Bind the Work run's answers about its passes (the last binding wins)."""

    _PASSES.stop, _PASSES.stopping = stop, stopping


def stop_run_pass(root: str, turn_id: str) -> tuple[Any, bool] | None:
    """Stop the run ``turn_id`` is a pass of: ``(the run's binding, its pass is running now)``, else None."""

    return None if _PASSES.stop is None else _PASSES.stop(root, turn_id)


def run_pass_stopping(root: str, turn_id: str) -> bool:
    """``turn_id`` is a pass of a run that has been told to stop."""

    return False if _PASSES.stopping is None else bool(_PASSES.stopping(root, turn_id))
