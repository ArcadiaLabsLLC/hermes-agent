"""A goal a device set on a chat stops with the device: once its row is gone, the round under way ends and none follows.

Upstream's goal loop judges each reply and queues the next round itself, and its record names nobody. So the serve notes
which device set or resumed a goal, and the session owner asks before each judgment whether that device's row still
stands. The goal is then paused, not lost: whoever resumes it starts a new round, which is theirs.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

__layer__ = "stores"

__all__ = ["note_a_devices_goal", "pause_goals_of_removed_devices"]

_KEPT = 500
_PAUSED = "the device that set it was removed"


def _path() -> Path:
    from .gateway_targets import peer_store_root
    from .locations import gateway_dir

    return gateway_dir(peer_store_root()) / "device_goals.json"


def _round(state: Any) -> str:
    return f"{state.created_at!r}:{state.round}"


def note_a_devices_goal(device_id: str, state: Any) -> None:
    """The round *state* stands in is *device_id*'s.

    Raises when it cannot be kept; the goal is set by then, and the caller answers an error.
    """

    from agent_runtime.secret_files import read_json_object, write_secure_json

    from .gateway_targets import peer_store_root
    from .serve_gateway_auth import store_lock
    from .standing import device_note

    with store_lock(peer_store_root()):
        noted = {**read_json_object(_path()), _round(state): device_note(peer_store_root(), device_id)}
        newest = sorted(noted.items(), key=lambda kept: float(kept[0].partition(":")[0]))[-_KEPT:]
        write_secure_json(_path(), dict(newest))


def _its_device_is_gone(state: Any) -> bool:
    from agent_runtime.secret_files import read_json_object

    from .gateway_targets import peer_store_root
    from .standing import noted_device_is_gone

    note = read_json_object(_path()).get(_round(state))
    return isinstance(note, dict) and noted_device_is_gone(peer_store_root(), note)


def pause_goals_of_removed_devices() -> None:
    """Called by the eternia-harness plugin's registration in a session owner. Once a process."""

    from hermes_cli.goals import GoalManager
    from hermes_cli.goals.manager import GOAL_RESUME_HINT

    evaluate = GoalManager.evaluate_after_turn
    if hasattr(evaluate, "__wrapped__"):
        return

    @functools.wraps(evaluate)
    def evaluated(self, *args, **kwargs):
        # MUTATION: skip it and test_a_removed_devices_goal_ends_with_its_round goes on for its next round.
        if self.judges_after_turn() and _its_device_is_gone(self.state):
            self.pause(_PAUSED)
            return {"status": "paused", "should_continue": False, "continuation_prompt": None, "verdict": "inactive",
                    "reason": _PAUSED, "message": f"⏸ Goal paused: {_PAUSED}. {GOAL_RESUME_HINT}."}
        return evaluate(self, *args, **kwargs)

    GoalManager.evaluate_after_turn = evaluated
