"""The runtime-default block and the repo-scope labels the frame carries.

The workspace and realm rows live in ``agent_runtime.store.rows``; the persona
(agent template) rows, the profile-template memo and the label sanitizers in
``agent_runtime.persona_templates.rows``.
"""

from __future__ import annotations

from agent_runtime.persona_templates.rows import _safe_model_label, _safe_repo_scope_label
from agent_runtime.repo_context import resolve_affected_repo_workdir

__layer__ = "stores"

__all__ = [
    "_repo_scope_entry",
    "_repo_scopes_summary",
    "runtime_default_summary",
]


def runtime_default_summary(cfg) -> dict:
    """The runtime default an agent with no persona default or instance override follows, resolved and
    provenance-stamped: the snapshot frame's ``runtime_default`` block and the body of
    ``runtime.default_model.get`` (``agent_runtime.providers.default_model.read_runtime_default_model``),
    built here once so the two never differ. Pinned by ``tests/agent_runtime/test_runtime_default_model.py``
    and the stream goldens (``tests/agent_runtime/test_stream_contract_fixture.py``)."""

    return {
        "model": _safe_model_label(cfg.default_model),
        "provider": _safe_model_label(cfg.default_provider),
        "api_mode": cfg.default_api_mode,
        "model_source": getattr(cfg, "default_model_source", "unset"),
        "provider_source": getattr(cfg, "default_provider_source", "unset"),
    }


def _repo_scopes_summary() -> dict:
    return {
        "harness": _repo_scope_entry("hermes-agent"),
        "frontend": _repo_scope_entry("EterniaLauncher"),
        "backend": _repo_scope_entry("EterniaBackend"),
    }


def _repo_scope_entry(alias: str) -> dict:
    resolved = resolve_affected_repo_workdir(alias)
    return {
        "label": _safe_repo_scope_label(alias),
        "resolved": resolved is not None,
    }
