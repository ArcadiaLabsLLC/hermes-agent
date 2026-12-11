"""The one refusal this feature's writes raise, with its reasons (models only)."""

from __future__ import annotations

from enum import Enum

__layer__ = "models"


class SkillGrantReason(str, Enum):
    INVALID = "invalid_request"
    WORKSPACE_NOT_FOUND = "workspace_not_found"


class SkillGrantRefused(Exception):
    """A workspace-skill write that changed nothing; ``reason`` says why."""

    def __init__(self, reason: SkillGrantReason, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message
