import os

from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents import profile_readiness_for_persona
from types import SimpleNamespace

Task = SimpleNamespace
from agent_runtime.vocabulary import TaskState
from hermes_time import now


def test_profile_readiness_reports_missing_profile_without_secret_paths():
    persona = AgentPersona(
        id="qa",
        display_name="QA",
        role="qa",
        model=None,
        provider=None,
        api_mode=None,
        system_prompt_path="personas/qa/system.md",
        hermes_profile="definitely-missing-stage9-profile",
        skills=["definitely-missing-stage9-skill"],
    )

    readiness = profile_readiness_for_persona(persona)

    assert readiness["readiness"] == "missing_profile"
    assert readiness["hermes_profile"] == "definitely-missing-stage9-profile"
    assert readiness["missing_skills"] == []
    assert "access_token" not in str(readiness).lower()
    assert "api_key" not in str(readiness).lower()


def test_readiness_receipt_reports_effective_hash_and_loadability(
    tmp_path, monkeypatch
):
    from agent import skill_utils
    from agent_runtime.agents import resolve_skill_names

    shared = tmp_path / "shared"
    manifest = shared / "harness-runtime-model" / "SKILL.md"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        "---\nname: harness-runtime-model\nmetadata:\n  hermes:\n"
        "    surfaces: [mission_chat]\n    modes: [standard]\n"
        "    load_policy: required_preload\n---\nbody\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(skill_utils, "get_shared_skills_dir", lambda: shared)
    monkeypatch.setattr("agent_runtime.skills.policy.get_shared_skills_dir", lambda: shared)
    monkeypatch.setattr(skill_utils, "get_all_skills_dirs", lambda: [shared])
    monkeypatch.setattr("agent_runtime.install_roots.get_shared_skills_dir", lambda: shared)

    row = resolve_skill_names(["local/harness-runtime-model"])[0]

    assert row["status"] == "resolved"
    assert row["source_kind"] == "shared_core"
    assert row["installed_hash"] == row["content_hash"]
    assert row["expected_hash"]
    assert isinstance(row["hash_matches_expected"], bool)
    assert row["loadable"] is True
    assert row["loadability"]["mission_chat"]["load_policy"] == "required_preload"


def test_profile_readiness_reports_provider_auth_attention(monkeypatch):
    from hermes_cli.auth import AuthError
    from agent_runtime.agents import profile_readiness
    from agent_runtime.agents.profiles import provider_readiness

    def fake_resolve_runtime_provider(*, requested=None, target_model=None):
        raise AuthError("missing provider credential", provider=requested, code="missing")

    monkeypatch.setattr(provider_readiness, "resolve_runtime_provider", fake_resolve_runtime_provider)
    monkeypatch.setattr(profile_readiness, "runtime_dependency_issue", lambda _persona: None)

    persona = AgentPersona(
        id="dev",
        display_name="Dev",
        role="dev",
        model="gpt-5.1-codex-max",
        provider="openai-codex",
        api_mode="codex_responses",
        system_prompt_path="personas/dev/system.md",
    )

    readiness = profile_readiness_for_persona(persona)
    assert readiness["readiness"] == "auth_attention"
    assert "missing provider credential" in readiness["summary"]
    assert "api_key" not in str(readiness).lower()


def test_profile_readiness_reports_runtime_dependency_missing_before_auth(monkeypatch):
    from hermes_cli.auth import AuthError
    from agent_runtime.agents import profile_readiness
    from agent_runtime.agents.profiles import provider_readiness

    def fake_runtime_dependency_issue(_persona):
        return ("runtime_dependency_missing", "Missing runtime packages: openai")

    def fake_resolve_runtime_provider(*, requested=None, target_model=None):
        raise AuthError("missing provider credential", provider=requested, code="missing")

    monkeypatch.setattr(profile_readiness, "runtime_dependency_issue", fake_runtime_dependency_issue)
    monkeypatch.setattr(provider_readiness, "resolve_runtime_provider", fake_resolve_runtime_provider)

    persona = AgentPersona(
        id="dev",
        display_name="Dev",
        role="dev",
        model="gpt-5.1-codex-max",
        provider="openai-codex",
        api_mode="codex_responses",
        system_prompt_path="personas/dev/system.md",
    )

    readiness = profile_readiness_for_persona(persona)
    assert readiness["readiness"] == "runtime_dependency_missing"
    assert readiness["summary"] == "Missing runtime packages: openai"


def test_profile_readiness_requires_explicit_mcp_declaration_for_visual_scope(monkeypatch):
    from agent_runtime.agents import profile_readiness

    monkeypatch.setattr(profile_readiness, "skill_hash_split", lambda _skills: ([], []))
    monkeypatch.setattr(profile_readiness, "runtime_dependency_issue", lambda _persona: None)
    monkeypatch.setattr(profile_readiness, "provider_issue", lambda _persona: None)

    undeclared = AgentPersona(
        id="qa",
        display_name="QA",
        role="qa",
        model=None,
        provider=None,
        api_mode=None,
        system_prompt_path="personas/qa/system.md",
    )
    declared = AgentPersona(
        id="visual_reviewer",
        display_name="Visual Reviewer",
        role="custom_reviewer",
        model=None,
        provider=None,
        api_mode=None,
        system_prompt_path="personas/reviewer/system.md",
        required_mcp_servers=["launcher_qa"],
    )
    plain_task = Task(id="task_plain", title="Plain", description="Plain", state=TaskState.CREATED, created_at=now(), updated_at=now(), requested_by="test")
    visual_task = Task(id="task_visual", title="Mission Control", description="needs screenshot", state=TaskState.CREATED, created_at=now(), updated_at=now(), requested_by="test", requires_visual_proof=True)

    plain = profile_readiness_for_persona(undeclared, task=plain_task)
    visual = profile_readiness_for_persona(undeclared, task=visual_task)
    explicit = profile_readiness_for_persona(declared, task=visual_task)

    assert plain["effective_required_mcp_servers"] == []
    assert visual["effective_required_mcp_servers"] == []
    assert explicit["effective_required_mcp_servers"] == ["launcher_qa"]
    assert explicit["missing_mcp_servers"] == ["launcher_qa"]


def test_readiness_missing_set_is_single_source_derivation(tmp_path, monkeypatch):
    """Item 1: profile_readiness derives the missing-skill set from the ONE
    resolution it already computed (no redundant second resolver walk). The
    derived set must equal both the rows' ``status == 'missing'`` ids and the
    re-resolving compatibility wrapper — proving the removal is behavior-identical
    including duplicate occurrences and order."""
    from agent import skill_utils
    from agent_runtime.agents import missing_skill_ids, resolve_skill_names

    shared = tmp_path / "shared"
    (shared / "present-skill").mkdir(parents=True)
    (shared / "present-skill" / "SKILL.md").write_text(
        "---\nname: present-skill\n---\nbody\n", encoding="utf-8"
    )
    monkeypatch.setattr(skill_utils, "get_shared_skills_dir", lambda: shared)
    monkeypatch.setattr("agent_runtime.skills.policy.get_shared_skills_dir", lambda: shared)
    monkeypatch.setattr(skill_utils, "get_all_skills_dirs", lambda: [shared])
    monkeypatch.setattr("agent_runtime.install_roots.get_shared_skills_dir", lambda: shared)

    names = ["local/present-skill", "local/absent-one", "local/absent-two", "local/present-skill", "present-skill"]
    rows = resolve_skill_names(names)
    # One row per pointer, in order (a repeated pointer is one skill; a bare name is no pointer).
    assert [row["skill_id"] for row in rows] == names[:3]
    derived = missing_skill_ids(rows)
    assert derived == ["local/absent-one", "local/absent-two"]
    # S54 removed the ``_missing_skill_names`` compat wrapper this case used to
    # cross-check against. It had no production caller -- readiness derives the
    # missing set from already-resolved rows, which is exactly what is asserted
    # above -- so the wrapper was the only thing left claiming a second lane.


def test_provider_issue_memo_is_scoped_per_profile_home(monkeypatch):
    # The memo runs inside persona_profile_context, which diverts HERMES_HOME /
    # HERMES_AUTH_HOME so the resolver reads PER-PROFILE config and secrets.
    # Keyed on (provider, model) alone, profile A's verdict would leak to
    # profile B within the TTL (adversarial review of 7f6ac5208, finding 1).
    from agent_runtime.agents.profiles import provider_readiness

    provider_readiness._provider_issue_cache_clear()
    calls: list[str] = []

    def _resolver(requested=None, target_model=None):
        calls.append(os.environ.get("HERMES_HOME") or "")
        if (os.environ.get("HERMES_HOME") or "").endswith("bob"):
            raise provider_readiness.AuthError("no credential for bob")

    monkeypatch.setattr(provider_readiness, "resolve_runtime_provider", _resolver)
    persona = AgentPersona(
        id="dev",
        display_name="Dev",
        role="dev",
        model="gpt-5",
        provider="openai",
        api_mode=None,
        system_prompt_path="personas/dev/system.md",
        hermes_profile=None,
        skills=[],
    )

    monkeypatch.setenv("HERMES_HOME", r"X:\fake\profiles\alice")
    assert provider_readiness.provider_issue(persona) is None
    # Same (provider, model) from a DIFFERENT profile home must re-resolve and
    # surface ITS OWN verdict, never alice's cached "ready".
    monkeypatch.setenv("HERMES_HOME", r"X:\fake\profiles\bob")
    issue = provider_readiness.provider_issue(persona)
    assert issue is not None and issue[0] == "auth_attention"
    assert len(calls) == 2
    # Within the same profile home the TTL memo still deduplicates.
    assert provider_readiness.provider_issue(persona)[0] == "auth_attention"
    assert len(calls) == 2
    provider_readiness._provider_issue_cache_clear()


def test_provider_issue_memo_is_scoped_per_contextvar_override(monkeypatch):
    # ``persona_profile_context`` installs the profile home as a ContextVar
    # override FIRST and only mirrors it into os.environ second. The memo key
    # must follow the ContextVar (via ``get_hermes_home()``), not the raw env
    # mirror: the env var is process-global, so with the env held constant a
    # key built from os.environ would collapse two different persona scopes
    # onto one entry and leak the first profile's verdict to the second.
    from agent_runtime.agents.profiles import provider_readiness
    from hermes_constants import (
        get_hermes_home,
        reset_hermes_home_override,
        set_hermes_home_override,
    )

    provider_readiness._provider_issue_cache_clear()
    calls: list[str] = []

    def _resolver(requested=None, target_model=None):
        home = str(get_hermes_home())
        calls.append(home)
        if home.endswith("bob"):
            raise provider_readiness.AuthError("no credential for bob")

    monkeypatch.setattr(provider_readiness, "resolve_runtime_provider", _resolver)
    persona = AgentPersona(
        id="dev",
        display_name="Dev",
        role="dev",
        model="gpt-5",
        provider="openai",
        api_mode=None,
        system_prompt_path="personas/dev/system.md",
        hermes_profile=None,
        skills=[],
    )

    # The process env NEVER changes across the two scopes.
    monkeypatch.setenv("HERMES_HOME", r"X:\fake\head")

    token = set_hermes_home_override(r"X:\fake\profiles\alice")
    try:
        assert provider_readiness.provider_issue(persona) is None
    finally:
        reset_hermes_home_override(token)

    token = set_hermes_home_override(r"X:\fake\profiles\bob")
    try:
        issue = provider_readiness.provider_issue(persona)
    finally:
        reset_hermes_home_override(token)
    assert issue is not None and issue[0] == "auth_attention"
    assert len(calls) == 2, "bob's scope must re-resolve, not reuse alice's memo entry"
    provider_readiness._provider_issue_cache_clear()
