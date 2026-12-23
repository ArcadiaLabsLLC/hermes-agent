"""The readiness words: each ``READINESS_*`` code a readiness row can carry and the issue that pairs one with its line."""

from __future__ import annotations

from typing import NamedTuple

__layer__ = "models"

__all__ = [
    "READINESS_AUTH_ATTENTION",
    "READINESS_CONFIG_ERROR",
    "READINESS_MCP_ATTENTION",
    "READINESS_MISSING_PROFILE",
    "READINESS_MISSING_SKILL",
    "READINESS_READY",
    "READINESS_RUNTIME_DEPENDENCY_MISSING",
    "READINESS_SKILL_COLLISION",
    "READINESS_SKILL_HASH_MISMATCH",
    "READINESS_SKILL_INVALID_SOURCE",
    "ReadinessIssue",
]

READINESS_READY = "ready"
READINESS_MISSING_PROFILE = "missing_profile"
READINESS_CONFIG_ERROR = "config_error"
READINESS_AUTH_ATTENTION = "auth_attention"
READINESS_MCP_ATTENTION = "mcp_attention"
READINESS_MISSING_SKILL = "missing_skill"
READINESS_SKILL_COLLISION = "skill_collision"
READINESS_SKILL_INVALID_SOURCE = "skill_invalid_source"
READINESS_SKILL_HASH_MISMATCH = "skill_hash_mismatch"
READINESS_RUNTIME_DEPENDENCY_MISSING = "runtime_dependency_missing"


class ReadinessIssue(NamedTuple):
    """One readiness finding: its code (a ``READINESS_*`` name) and the line the operator reads."""

    code: str
    summary: str
