"""RT-SKILL-FRESHNESS-CHECK: an agent is told when the manual it runs with is behind its shipped source.

HERMES_HOME is a per-test tempdir (conftest), so the shared skills root is this test's own; the shipped
source is a harness skill's (``install.harness_skill_source_root``), pointed at the test's tmp_path.
"""
from __future__ import annotations

import dataclasses
import types
from pathlib import Path

import pytest

from agent_runtime.mcp_admission.vocabulary import MCP_OPERATING_SKILL_STALE
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.mcp_admission.outcomes import render_stale_manual_clause
from agent_runtime.skills import skill_version, stale_skill

SKILL = "launcher-mcp-operations"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    from agent_runtime.skills import install

    monkeypatch.delenv("HERMES_SHARED_SKILLS", raising=False)
    monkeypatch.setattr(install, "harness_skill_source_root", lambda: tmp_path / "shipped")
    monkeypatch.setattr(install, "HARNESS_SKILLS", install.HARNESS_SKILLS | {SKILL, "eternia-level-editing"})


def _package(base: Path, version: str | None, slug: str = SKILL) -> Path:
    pkg = base.joinpath(*slug.split("/"))
    pkg.mkdir(parents=True, exist_ok=True)
    line = f"version: {version}\n" if version is not None else ""
    (pkg / "SKILL.md").write_text(f"---\nname: {slug.split('/')[-1]}\n{line}---\n# Body\n", encoding="utf-8")
    return pkg


def _shipped(tmp_path: Path, version: str | None, slug: str = SKILL) -> Path:
    """This install's shipped source of ``slug`` at ``version``."""
    return _package(tmp_path / "shipped", version, slug=slug)


def test_a_newer_shipped_source_makes_the_live_copy_stale(tmp_path):
    _package(get_shared_skills_dir(), "2.1.0")
    source = _shipped(tmp_path, "2.2.0")

    stale = stale_skill(SKILL)

    assert stale is not None
    assert (stale.live_version, stale.shipped_version, stale.source) == ("2.1.0", "2.2.0", f"path:{source}")


@pytest.mark.parametrize("shipped", ["2.1.0", "2.1", "2.0.9", "not-a-version", None])
def test_an_equal_older_or_unreadable_source_says_nothing(tmp_path, shipped):
    _package(get_shared_skills_dir(), "2.1.0")
    _shipped(tmp_path, shipped)

    assert stale_skill(SKILL) is None


def test_an_unversioned_live_copy_is_behind_any_versioned_source_and_absence_is_not_staleness(tmp_path):
    assert stale_skill(SKILL) is None  # no live copy: the resolver's fact, not this one
    _shipped(tmp_path, "1.0.0")
    assert stale_skill(SKILL) is None
    _package(get_shared_skills_dir(), None)
    assert skill_version(get_shared_skills_dir() / SKILL) is None
    stale = stale_skill(SKILL)
    assert stale is not None and stale.live_version is None


def test_the_clause_names_the_code_both_versions_and_the_source(tmp_path):
    _package(get_shared_skills_dir(), "2.1.0")
    source = _shipped(tmp_path, "2.2.0")

    clause = render_stale_manual_clause([stale_skill(SKILL)])

    assert MCP_OPERATING_SKILL_STALE in clause and "2.1.0" in clause and "2.2.0" in clause and str(source) in clause
    assert render_stale_manual_clause([]) == ""


def test_the_admission_line_tells_the_agent_its_admitted_manual_is_stale(tmp_path, monkeypatch):
    from agent_runtime.chat_tools import chat_lane_scope
    from agent_runtime.mcp_admission import McpAdmission
    from agent_runtime.mcp_admission.vocabulary import LANE_MISSION_CHAT
    from tests.agent_runtime.persona_samples import sample_personas

    admission = McpAdmission(lane=LANE_MISSION_CHAT, role="qa", permission_mode="profile_default", enabled=True,
                             requested=("launcher_qa",), server_names=("launcher_qa",),
                             server_configs={"launcher_qa": {"command": "noop"}})
    monkeypatch.setattr(chat_lane_scope, "admission_enabled", lambda: True)
    monkeypatch.setattr(chat_lane_scope, "resolve_mcp_admission", lambda *_a, **_k: admission)
    monkeypatch.setattr(chat_lane_scope, "permission_options_for_chat",
                        lambda *_a, **_k: types.SimpleNamespace(permission_mode="profile_default"))
    qa = {persona.id: persona for persona in sample_personas()}["qa"]
    _package(get_shared_skills_dir(), "2.1.0")

    fresh = chat_lane_scope.mission_chat_admission_line(qa, session_id=None)
    assert fresh == "- MCP tools: Admitted on this turn: launcher_qa."
    _shipped(tmp_path, "2.2.0")
    stale = chat_lane_scope.mission_chat_admission_line(qa, session_id=None)
    assert stale.startswith(fresh) and MCP_OPERATING_SKILL_STALE in stale and "\n" not in stale
    # A persona never granted the manual is never told about it.
    ungranted = dataclasses.replace(qa, skills=["local/harness-qa-verdict"])
    assert chat_lane_scope.mission_chat_admission_line(ungranted, session_id=None) == fresh


def test_the_level_editing_manual_is_held_to_the_same_freshness_check(tmp_path, monkeypatch):
    """RT-LEVEL-SKILL-PRELOAD: an admitted, granted ``eternia-level-editing`` behind its
    launcher source is named on the admission line like the first manual."""

    from agent_runtime.chat_tools import chat_lane_scope
    from agent_runtime.mcp_admission import McpAdmission
    from agent_runtime.mcp_admission.vocabulary import LANE_MISSION_CHAT
    from tests.agent_runtime.persona_samples import sample_personas

    level = "eternia-level-editing"
    admission = McpAdmission(lane=LANE_MISSION_CHAT, role="qa", permission_mode="profile_default", enabled=True,
                             requested=("launcher_qa",), server_names=("launcher_qa",),
                             server_configs={"launcher_qa": {"command": "noop"}})
    monkeypatch.setattr(chat_lane_scope, "admission_enabled", lambda: True)
    monkeypatch.setattr(chat_lane_scope, "resolve_mcp_admission", lambda *_a, **_k: admission)
    monkeypatch.setattr(chat_lane_scope, "permission_options_for_chat",
                        lambda *_a, **_k: types.SimpleNamespace(permission_mode="profile_default"))
    qa = {persona.id: persona for persona in sample_personas()}["qa"]
    qa = dataclasses.replace(qa, skills=[*qa.skills, f"local/{level}"])
    _package(get_shared_skills_dir(), "1.0.0", slug=level)
    _shipped(tmp_path, "1.1.0", slug=level)

    line = chat_lane_scope.mission_chat_admission_line(qa, session_id=None)

    assert f"Operating manual {level} is stale ({MCP_OPERATING_SKILL_STALE})" in line
    assert "version 1.0.0" in line and "version 1.1.0" in line
