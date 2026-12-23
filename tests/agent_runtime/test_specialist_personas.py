from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.agents import _agent_summary


def _personas_by_id():
    from agent_runtime.agents import AgentStore

    return {persona.id: persona for persona in AgentStore().list_all()}


def test_snapshot_agent_summaries_are_collection_based_and_redaction_safe(monkeypatch):
    # _agent_summary sources readiness through the shared TTL-memoized
    # profile_readiness_for_visibility seam (one compute per agent per build),
    # so stub that rather than the raw profile_readiness_for_persona.
    monkeypatch.setattr(
        "agent_runtime.agents.identity.persona_templates.rows.profile_readiness_for_visibility",
        lambda persona: {
            "readiness": "ready",
            "summary": "ready",
            "missing_skills": [],
            "missing_mcp_servers": [],
        },
    )
    summaries = [_agent_summary(persona) for persona in _personas_by_id().values()]
    by_id = {summary["persona_id"]: summary for summary in summaries}

    assert by_id["dev"]["display_name"] in {"Launcher Dev Agent", "Frontend Dev"}
    assert by_id["dev"]["repo_scope_label"] == "EterniaLauncher"
    assert by_id["dev"]["core_context_files"] == "isolated"
    assert by_id["backend_dev"]["display_name"] in {"Backend Dev Agent", "Backend Dev"}
    assert by_id["backend_dev"]["hermes_profile"] == "backend-dev"
    assert by_id["backend_dev"]["repo_scope_label"] == "EterniaBackend"
    assert by_id["backend_dev"]["core_context_files"] == "isolated"

    # Snapshot/model surfaces may expose approved labels and profile ids, but not raw local paths.
    rendered = repr(summaries)
    assert "C:/Users" not in rendered
    assert "C:\\Users" not in rendered
    assert "X:/Unreal Engine" not in rendered
    assert "X:\\Unreal Engine" not in rendered
