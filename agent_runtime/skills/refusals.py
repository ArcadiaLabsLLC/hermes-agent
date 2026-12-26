"""The one refusal this feature's writes and realm-folder reads raise, with its reasons (models only)."""

from __future__ import annotations

from enum import Enum

from agent_runtime.vocabulary import Refusal

__layer__ = "models"


class SkillGrantReason(str, Enum):
    INVALID = "invalid_request"
    WORKSPACE_NOT_FOUND = "workspace_not_found"
    REALM_NOT_FOUND = "realm_not_found"
    REALM_NOT_CLONED = "realm_not_cloned"
    SKILL_NOT_FOUND = "skill_not_found"
    SKILL_STAYS_LOCAL = "skill_stays_local"
    SKILL_NAME_TAKEN = "skill_name_taken"
    SKILL_NOT_LINKED = "skill_not_linked"
    PUBLISH_RIGHT_REQUIRED = "publish_right_required"


class SkillGrantRefused(Refusal):
    """A skill write (or a realm-folder read) that changed nothing; ``reason`` says why, ``detail`` is the share
    check's own code when ``reason`` is ``skill_stays_local``, the realm's publish refusal code when it is
    ``publish_right_required``. ``safe_details`` names the file a package is held back for (``paths``, ``lines``)."""

    def __init__(self, reason: SkillGrantReason, message: str, *, detail: str | None = None,
                 safe_details: dict | None = None):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.detail = detail
        self.safe_details = safe_details or {}
