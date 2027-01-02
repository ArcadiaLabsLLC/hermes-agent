"""What a claimed row's turn is given: its ``Assignment`` and ``GoalMode``, and the origin keys a row's run carries.

``persona_turn.PersonaTurnExecutor.start_from`` queues an assignment as one turn of its agent's chat root
(``chat_turn.queue_turn``); the run is read back where the chat holds it (``persona_turn.live_runs``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from agent_runtime.work.boards.work_store.grammar import RowRef
from agent_runtime.work.boards.work_store.models import Brief

__layer__ = "lanes"
__all__ = ["REPEATS_ORIGIN_KEY", "WORKSPACE_ORIGIN_KEY", "Assignment", "Brief", "GoalMode"]

#: The origin key naming the workspace a claimed row's turn works in (``engine.start_row_turn`` writes it): the
#: engine's lane cap counts runs by it.
WORKSPACE_ORIGIN_KEY = "work_workspace"
#: The origin key marking a run of a repeating schedule: the row tool's ``done`` releases its row for the next fire.
REPEATS_ORIGIN_KEY = "repeats"


class GoalMode(StrEnum):
    NONE = "none"
    UNTIL_DONE = "until_done"


@dataclass(frozen=True)
class Assignment:
    rows: tuple[RowRef, ...]
    persona_instance_id: str
    brief: Brief
    request_id: str
    goal_mode: GoalMode = GoalMode.NONE
    #: Gates from ``brief.tests`` for an ``UNTIL_DONE`` goal — on by default (owner ruling 2026-10-18).
    goal_gates: bool = True
    #: Skills the row lends the run (``skills:`` segment) — derived, never a second store.
    skills: tuple[str, ...] = ()
    #: The saved chat the run works in, as a schedule names it; None: its agent's current one.
    chat_id: str | None = None
