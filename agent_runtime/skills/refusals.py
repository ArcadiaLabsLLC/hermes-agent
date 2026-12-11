"""The one refusal this feature's writes raise, with its reasons (models only)."""

from __future__ import annotations

from enum import Enum

__layer__ = "models"


class SkillGrantReason(str, Enum):
    INVALID = "invalid_request"
    WORKSPACE_NOT_FOUND = "workspace_not_found"
    REALM_NOT_FOUND = "realm_not_found"
    AGENT_NOT_FOUND = "agent_not_found"
    AGENT_NOT_IN_REALM = "agent_not_in_realm"
    SKILL_NOT_IN_REALM = "skill_not_in_realm"
    SKILL_NOT_FETCHED = "skill_not_fetched"
    FETCH_REFUSED = "skill_fetch_refused"


class SkillGrantRefused(Exception):
    """A workspace-skill or give-from-realm write that changed nothing; ``reason`` says why."""

    def __init__(self, reason: SkillGrantReason, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message
