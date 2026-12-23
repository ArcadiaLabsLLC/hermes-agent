"""The typed reason a config path field could not be resolved, and the codes it carries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__layer__ = "models"

__all__ = [
    "ISSUE_INVALID_REGISTRY",
    "ISSUE_INVALID_ROOT_TOKEN",
    "ISSUE_MCP_TEMPLATE_DRIFT",
    "ISSUE_PLATFORM_UNSUPPORTED",
    "ISSUE_ROOT_AMBIGUOUS",
    "ISSUE_ROOT_TARGET_MISSING",
    "ISSUE_UNBOUND_ROOT",
    "PathTokenIssue",
    "set_root_command",
]


ISSUE_UNBOUND_ROOT = "unbound_root"
ISSUE_ROOT_TARGET_MISSING = "root_target_missing"
#: A name only slot folders bind, read with no workspace that binds it, and two workspaces bind it to
#: different folders: nothing resolves (never first-wins). Plan machine-roots-two-halves §2.3.
ISSUE_ROOT_AMBIGUOUS = "root_ambiguous"
ISSUE_INVALID_ROOT_TOKEN = "invalid_root_token"
ISSUE_INVALID_REGISTRY = "invalid_registry"
ISSUE_PLATFORM_UNSUPPORTED = "platform_unsupported"
# A configured MCP block that does not match its canonical template.
#
# BLOCKING since 2026-08-01 (operator ruling). It was advisory for exactly one
# window — while live configs still carried the drift this describes, so that
# reporting it could not call a running profile broken before anyone had been
# given the chance to fix it. The rationale for the flip: a drifted block
# "works" solely because some OTHER repo happens to carry a fallback for the
# field it omits — agreement by coincidence, which is exactly the failure mode
# that stays invisible until the fallback moves. Every code in this module now
# means the same thing: this declaration is not usable as written, and readiness
# must say so. Reporting stays report-only — nothing here rewrites a config.
ISSUE_MCP_TEMPLATE_DRIFT = "mcp_server_template_drift"


@dataclass(frozen=True, slots=True)
class PathTokenIssue:
    """One typed reason a config path field could not be resolved."""

    code: str
    summary: str
    fix_hint: str
    field: str = ""
    root_name: str = ""

    def row(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "field": self.field,
            "root_name": self.root_name,
            "summary": self.summary,
            "fix_hint": self.fix_hint,
        }


def set_root_command(name: str) -> str:
    """The command that binds root ``name``, as every fix hint gives it."""
    return f"hermes harness roots set {name} <absolute-local-path>"
