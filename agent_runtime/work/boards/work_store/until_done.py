"""A persona claim that asks its run to keep going until the task is done (``RT-WORK-CLAIM-RUNS-UNTIL-DONE``).

Owner ruling 2026-11-12 on ``EterniaLauncher`` row ``COMP-WORK-V1-DECIDE-GOAL-MODE``: "it should keep going
till it judges that the users intent is complete" — at most :data:`chat_goal.MAX_PASSES` passes, 30 minutes
per pass (``goal_turns.pass_max_seconds``), a visible Stop, done judged against the task's text and its tests.

Two things live here, each read by one caller. The claim's goal mode is no file of its own: the claim starts its
turn at once and hands the mode to it (``engine.WorkEngine.start``; it rides the run's goal binding after that).

* **What done means.** :func:`objective` is the task's title and body, the goal the judge reads;
  :func:`gate_commands` are the test commands the body names — every code span on a line that starts
  ``Test:`` / ``Tests:`` — which become goal gates (``Brief.tests``).
* **The wire word.** :func:`goal_mode_of` reads a request's ``goal_mode``; an unknown word refuses
  ``goal_mode_unsupported``.

Pinned by ``tests/agent_runtime/work_store/test_until_done_claim.py``.
"""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = ["GOAL_MODES", "NONE", "UNTIL_DONE", "gate_commands", "goal_mode_of", "objective"]

#: The wire words of ``executor.GoalMode``, spelled here because this module sits below the executor
#: contract (the claim door, a store, writes it); the pinning test holds the two sets equal.
NONE, UNTIL_DONE = "none", "until_done"
GOAL_MODES: tuple[str, ...] = (NONE, UNTIL_DONE)

_TEST_LINE = re.compile(r"^[\s>*\-]*\**tests?\**\s*:", re.IGNORECASE)
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_MAX_GATES = 8


def goal_mode_of(value: Any) -> str:
    """A request's ``goal_mode`` word: absent is ``none``; a word that is no goal mode refuses."""

    if value is None:
        return NONE
    if value not in GOAL_MODES:
        raise WorkRefused(Reason.GOAL_MODE_UNSUPPORTED, "goal_mode is none | until_done")
    return str(value)


def objective(title: str, body: str) -> str:
    """What the goal judge measures done against: the task's title, then its body."""

    return f"{title}\n\n{body.strip()}" if body.strip() and body.strip() != title.strip() else title


def gate_commands(body: str) -> tuple[str, ...]:
    """The test commands the task's body names: every code span on a ``Test:`` / ``Tests:`` line, in order."""

    found = [span.strip() for line in str(body or "").splitlines() if _TEST_LINE.match(line)
             for span in _CODE_SPAN.findall(line)]
    return tuple(dict.fromkeys(command for command in found if command))[:_MAX_GATES]
