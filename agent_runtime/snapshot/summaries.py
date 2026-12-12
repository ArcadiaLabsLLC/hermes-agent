"""The repo-scope labels the frame carries (its runtime-default block is ``providers.runtime_default_summary``).

The workspace and realm rows live in ``agent_runtime.workspaces.manage.workspace_rows``; the persona
(agent template) rows, the profile-template memo and the label sanitizers in
``agent_runtime.agents.identity.persona_templates.rows``.
"""

from __future__ import annotations

from agent_runtime.agents import safe_repo_scope_label
from agent_runtime.repo_context import resolve_affected_repo_workdir

__layer__ = "stores"

__all__ = [
    "_repo_scope_entry",
    "_repo_scopes_summary",
]


def _repo_scopes_summary() -> dict:
    return {
        "harness": _repo_scope_entry("hermes-agent"),
        "frontend": _repo_scope_entry("EterniaLauncher"),
        "backend": _repo_scope_entry("EterniaBackend"),
    }


def _repo_scope_entry(alias: str) -> dict:
    resolved = resolve_affected_repo_workdir(alias)
    return {
        "label": safe_repo_scope_label(alias),
        "resolved": resolved is not None,
    }
