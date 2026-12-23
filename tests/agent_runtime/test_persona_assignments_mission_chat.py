"""Mission chat turns (model override, skills, persistence, replay) and profile-persona prompt observability.

Split from one 5,169-line file so the per-file runner parallelises it
(FH-PREPUSH-TOUCHED-OVER-BUDGET-PERSONA-ASSIGNMENTS); shared helpers live in
``tests/agent_runtime/persona_assignments_helpers.py``.
"""

from __future__ import annotations

from persistence.conversation.sessions import NewSession


import json

import pytest

from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agent_views import persona_instance_summary, persona_instance_tool_detail
from agent_runtime.chat_tools.permission_default import default_permission_mode
from tests.agent_runtime.persona_assignments_helpers import (
    REPO_ROOT,
    _assignment_config,
    _persona,
    _TranscriptDB,
)

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


def test_prompt_observability_reports_redaction_safe_available_skill_catalog(
    monkeypatch, isolate_agent_runtime_root
):
    from agent_runtime import prompt_observability
    from tools import skills_tool

    monkeypatch.setattr(
        skills_tool,
        "find_all_skills",
        lambda: [
            {
                "name": "deep-audit",
                "description": "Inspect the runtime deeply.",
                "category": "harness",
                "identifier": "harness/deep-audit",
            }
        ],
    )
    context = prompt_observability.mission_chat_prompt_observability(
        persona=_persona("dev"),
        session_id="persona_chat_personainst_dev_agent_1",
    )

    skill = context["available_skills"][0]
    assert skill["name"] == "deep-audit"
    assert skill["status"] == "available"
    assert skill["load_state"] == "catalog_only"
    assert skill["resolution_status"] == "missing"
    assert skill["loadable"] is False
    assert skill["hash_tracked"] is False
    assert skill["content_hash"] is None
    assert skill["category"] == "harness"
    assert skill["description"] == "Inspect the runtime deeply."
    assert "content" not in skill
    # C1 record-once (2026-07-17): the `skills_catalog` alias key is retired —
    # the row carries ONE canonical copy (`available_skills`), no compat
    # emission (ruling 0).
    assert "skills_catalog" not in context


def test_profile_persona_resolution_does_not_borrow_role_skills(monkeypatch, isolate_agent_runtime_root):

    cfg = _assignment_config()
    cfg.default_provider = "openai-codex"
    cfg.default_model = "gpt-default"
    cfg.personas["neko_supervisor"] = {
        "display_name": "Neko Mission Lead",
        "hermes_profile": "alice",
        "provider": "openai-codex",
        "model": "gpt-5.5",
        "api_mode": "codex_responses",
        "skills": ["harness-mission-lead", "systematic-debugging"],
    }

    from agent_runtime.agents import persona_by_id
    from tests.agent_runtime.persona_samples import save_discovered_profile_persona

    # No stored persona owns ``alice`` (the config entry declares no persona): nothing to resolve.
    assert persona_by_id(cfg, "profile_alice") is None

    save_discovered_profile_persona("alice")
    persona = persona_by_id(cfg, "profile_alice")

    assert persona is not None
    assert persona.id == "profile_alice"
    assert persona.hermes_profile == "alice"
    assert persona.skills == []
    assert not hasattr(persona, "toolsets")


def test_a_profile_spelling_names_only_the_persona_with_that_exact_id(
    monkeypatch, isolate_agent_runtime_root
):
    exact = _persona("profile_shared")
    exact.hermes_profile = "different"
    owner = _persona("owner")
    owner.hermes_profile = "shared"
    monkeypatch.setattr("agent_runtime.agents.create.agent_create.roster.ensure_persisted_personas", lambda _cfg: [owner, exact])

    from agent_runtime.agents import persona_by_id

    assert persona_by_id(_assignment_config(), "profile_shared") is exact
    assert persona_by_id(_assignment_config(), "profile_different") is None


def test_profile_prompt_observability_uses_profile_skills_and_chat_title(
    monkeypatch,
    tmp_path,
    isolate_agent_runtime_root,
):
    from agent_runtime import prompt_observability

    profile_dir = tmp_path / "alice"
    profile_dir.mkdir()
    (profile_dir / ".skills_prompt_snapshot.json").write_text(
        json.dumps(
            {
                "skills": [
                    {"skill_name": "agent-runtime-harness"},
                    {"skill_name": "creative-ideation"},
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(prompt_observability.context_budget, "get_profile_dir", lambda profile: profile_dir)
    monkeypatch.setattr(prompt_observability.context_files, "get_profile_dir", lambda profile: profile_dir)
    db = _TranscriptDB()
    db.sessions.create(NewSession(session_id="persona_chat_alice", source="agent_runtime_persona_chat"))
    db.sessions.set_title("persona_chat_alice", "Alice Agent chat")

    context = prompt_observability.mission_chat_prompt_observability(
        persona=AgentPersona(
            id="profile_alice",
            display_name="Alice Agent",
            role="profile",
            hermes_profile="alice",
            skills=[],
        ),
        persona_instance_id="personainst_profile_alice",
        session_id="persona_chat_alice",
        session_db=db,
    )

    assert context["chat_id"] == "persona_chat_alice"
    assert context["chat_title"] == "Alice Agent chat"
    assert context["chat_name"] == "Alice Agent chat"
    assert context["chat"]["source"] == "agent_runtime_persona_chat"
    assert context["used_skills"] == []
    assert [item["name"] for item in context["accessible_skills"]] == [
        "agent-runtime-harness",
        "creative-ideation",
    ]
    # C1 record-once (2026-07-17): the `skills` alias key is retired — one
    # canonical copy (`accessible_skills`), no compat emission (ruling 0).
    assert "skills" not in context
    assert {item["source"] for item in context["accessible_skills"]} == {
        "profile_skills_snapshot"
    }
    assert {item["status"] for item in context["accessible_skills"]} == {"missing"}
    assert {item["load_state"] for item in context["accessible_skills"]} == {
        "assigned_not_loaded"
    }
    assert all(not item["hash_tracked"] for item in context["accessible_skills"])


def test_prompt_observability_reports_used_skill_from_skill_view_trace(
    monkeypatch,
    tmp_path,
    isolate_agent_runtime_root,
):
    from agent_runtime import prompt_observability

    profile_dir = tmp_path / "alice"
    profile_dir.mkdir()
    (profile_dir / ".skills_prompt_snapshot.json").write_text(
        json.dumps({"skills": [{"skill_name": "agent-runtime-harness"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(prompt_observability.context_budget, "get_profile_dir", lambda profile: profile_dir)
    monkeypatch.setattr(prompt_observability.context_files, "get_profile_dir", lambda profile: profile_dir)

    context = prompt_observability.mission_chat_prompt_observability(
        persona=AgentPersona(
            id="profile_alice",
            display_name="Alice Agent",
            role="profile",
            hermes_profile="alice",
            skills=[],
        ),
        persona_instance_id="personainst_profile_alice",
        session_id="persona_chat_alice",
        trace_events=[
            {
                "tool_name": "skill_view",
                "step": "tool_finished",
                "status": "passed",
                "skill_name": "agent-runtime-harness",
            },
            {
                "tool_name": "skills_list",
                "step": "tool_finished",
                "status": "passed",
                "skill_name": "creative-ideation",
            },
        ],
    )

    assert [item["name"] for item in context["used_skills"]] == [
        "agent-runtime-harness"
    ]
    assert context["used_skills"][0]["source"] == "skill_view_trace"


def _alice_persona() -> AgentPersona:
    """The stored ``profile_alice`` persona a profile-backed instance is shown as (its profile is its persona's)."""

    return AgentPersona(id="profile_alice", display_name="Alice Agent", role="profile",
                        hermes_profile="alice", skills=[])


def test_profile_persona_instance_summary_includes_tool_visibility(isolate_agent_runtime_root):
    instance = PersonaInstance(
        id="personainst_profile_alice",
        persona_id="profile_alice",
        role="profile",
        display_name="Alice Agent",
        runtime_root=str(REPO_ROOT),
        mode="chat",
        default_chat_session_id="persona_chat_personainst_profile_alice_e898c1dc3794",
    )

    summary = persona_instance_summary(instance, _alice_persona())

    # Residue-slim R2: the summary keeps only the head SCALARS + a typed
    # visibility_ref pointer; the heavy payloads (and the retired agent_hud_state)
    # leave the wire row.
    assert "tool_resolution" not in summary
    assert "turn_tool_context" not in summary
    assert "permission_state" not in summary
    assert "agent_hud_state" not in summary
    assert "blocked_tools" not in summary
    # The runtime DEFAULT posture since the 2026-08-09 ruling — the drawer must
    # render what a turn actually gets, not a bounded literal.
    assert summary["permission_mode"] == default_permission_mode()
    assert summary["permission_mode"] == "unbounded"
    assert isinstance(summary["mutation_boundary"], dict)
    assert isinstance(summary["tool_count"], int)
    assert summary["blocked_tools_count"] >= 0
    assert summary["visibility_ref"]["evicted"] is True
    assert summary["visibility_ref"]["id"] == "personainst_profile_alice"
    assert "agent_hud_state" not in summary["visibility_ref"]["fields"]

    # The full payloads are rebuilt on demand by persona_instance_tool_detail (the
    # `harness persona-instance detail` body) — the same bytes the frame used to
    # carry, minus the retired agent_hud_state.
    detail = persona_instance_tool_detail(instance, _alice_persona())
    assert detail["tool_resolution"]["persona_id"] == "profile_alice"
    assert detail["turn_tool_context"]["persona_id"] == "profile_alice"
    # T9b: this preview is the persona instance's operator CHAT lane, so it
    # reflects whatever that lane actually ships. Under the 2026-08-09 runtime
    # default (`unbounded`) the T3/T6a cost cuts do not apply, so the dev toolkit
    # is present — the preview would be LYING if it still hid it (the bounded
    # shape is pinned by the companion test below).
    final_tools = detail["tool_resolution"]["final_model_tools"]
    assert "read_file" in final_tools
    assert "terminal" in final_tools
    assert "agent_chat_send" in final_tools
    assert "clarify" in final_tools
    # The persona-safety blocks yield to the mode; registry hygiene never does.
    assert "send_message" not in detail["tool_resolution"]["blocked_tool_names"]
    assert "kanban_create" in detail["tool_resolution"]["blocked_tool_names"]
    assert detail["permission_state"]["mode"] == "unbounded"
    assert "agent_hud_state" not in detail
    assert summary["tool_count"] == len(detail["tool_resolution"]["final_model_tools"])


def test_profile_persona_instance_preview_reflects_an_operator_restriction(
    isolate_agent_runtime_root, bounded_chat_session
):
    """The same preview, for a session an operator narrowed.

    The chat-lane cost policy (T3/T6a) is alive and unchanged — it just no longer
    applies to the DEFAULT posture. This is the tier it does apply to, and the
    preview must track it rather than reporting one fixed shape.
    """

    session_id = "persona_chat_personainst_profile_alice_e898c1dc3794"
    bounded_chat_session("profile_alice", session_id)
    instance = PersonaInstance(
        id="personainst_profile_alice",
        persona_id="profile_alice",
        role="profile",
        display_name="Alice Agent",
        runtime_root=str(REPO_ROOT),
        mode="chat",
        default_chat_session_id=session_id,
    )

    summary = persona_instance_summary(instance, _alice_persona())
    detail = persona_instance_tool_detail(instance, _alice_persona())
    final_tools = detail["tool_resolution"]["final_model_tools"]

    assert summary["permission_mode"] == "profile_default"
    assert "read_file" not in final_tools
    assert "terminal" not in final_tools
    assert "execute_code" not in final_tools
    assert "mission_goal_create" not in final_tools
    assert "agent_chat_send" in final_tools
    assert "clarify" in final_tools
    assert "send_message" in detail["tool_resolution"]["blocked_tool_names"]
    assert detail["permission_state"]["mode"] == "profile_default"
