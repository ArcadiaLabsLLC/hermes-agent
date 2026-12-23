"""Profile admission, native execution and budget failures."""

from __future__ import annotations

__layer__ = "models"

__all__ = ["_NO_WALL_BUDGET_SECONDS", "ProfileRunnerError", "RunBudgetExceeded"]


class ProfileRunnerError(RuntimeError):
    """The turn's policy refused it, or could not run it."""


class RunBudgetExceeded(ProfileRunnerError):
    """A confirmed budget exhaustion, distinct from an uncertain execution."""


# Unbounded runs keep the same checkpoint shape without arming a timer.
_NO_WALL_BUDGET_SECONDS = 3650.0 * 24 * 3600
