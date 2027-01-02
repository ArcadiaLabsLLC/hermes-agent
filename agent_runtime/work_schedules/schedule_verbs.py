"""The schedule verbs' names, apart from what runs them: the serve's calls and the agents' tool are registered by name
in every process, and only a process that uses one loads the scheduler."""

from __future__ import annotations

__layer__ = "models"
__all__ = ["SCHEDULE_VERBS"]

SCHEDULE_VERBS = ("arm", "disarm", "list", "pause", "resume", "move")
