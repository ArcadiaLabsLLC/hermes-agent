"""The harness agents' background review: prompts without the always-write push, measured timings,
and an agent's write refused on a skill set to manual (RT-REVIEW-WRITE-BIAS-UPSTREAM, RT-CURATOR-COST-FROM-TURN-RECORD,
RT-END-SKILL-REVIEW-STAGES-SKILL-WRITES-THROUGH-UPSTREAMS-WRITE-APPROVAL).

Each test names the mutation that kills it (recorded in the landing commit).
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from agent_runtime.skill_review import review_prompts
from agent_runtime.vocabulary import bind_persona_turn_agent


# Mutation: drop a ``PUSH_CUTS`` row -> its phrase survives in a harness prompt. The upstream
# half is the positive control: if upstream stops pushing, this test says so instead of passing.
def test_the_harness_prompts_cut_upstreams_push_and_add_the_claims_rule():
    from agent.background_review import _COMBINED_REVIEW_PROMPT, _SKILL_REVIEW_PROMPT

    def pushes(prompt):
        return [m for m in ("Be ACTIVE", "missed learning opportunity", "should NOT be the default", "as a default")
                if m in prompt]

    assert pushes(_SKILL_REVIEW_PROMPT) and pushes(_COMBINED_REVIEW_PROMPT)
    for prompt in review_prompts.harness_review_prompts():
        assert pushes(prompt) == []
        assert review_prompts.VERIFIABLE_CLAIMS_BLOCK in prompt
        assert "Nothing to save." in prompt


# Mutation: fold the PRINTED clock instead of the hook's ``duration_ms`` (or skip the re-arm)
# -> the 202601 ms row is missing from the prompt upstream's spawn reads.
def test_a_turns_measured_timings_reach_the_prompt_upstreams_spawn_reads():
    from agent.background_review import spawn_background_review_thread

    agent = SimpleNamespace(_persona_chat_turn_id="turn-1")
    with bind_persona_turn_agent(agent):
        review_prompts.on_post_tool_call(
            tool_name="terminal", args={"command": "flutter test x_test.dart"},
            result=json.dumps({"output": "00:01 +1: All tests passed!", "exit_code": 0}), duration_ms=202601)
        review_prompts.on_post_tool_call(
            tool_name="terminal", args={"command": "grep -rn x lib"},
            result=json.dumps({"output": "", "exit_code": 124}), duration_ms=60883)
    _target, prompt = spawn_background_review_thread(agent, [], review_skills=True, task_cfg={})
    assert prompt == agent._SKILL_REVIEW_PROMPT
    assert "terminal 202601 ms exit 0: flutter test x_test.dart" in prompt
    assert "terminal 60883 ms TIMED OUT exit 124: grep -rn x lib" in prompt
    assert prompt.index("202601 ms") < prompt.index("60883 ms")  # slowest first
    assert "2 call(s), 263484 ms in tools" in agent._COMBINED_REVIEW_PROMPT

    agent._persona_chat_turn_id = "turn-2"  # a new turn starts a new ledger
    review_prompts.arm_review_prompts(agent)
    assert "202601" not in agent._SKILL_REVIEW_PROMPT
    assert "none recorded — write no cost" in agent._SKILL_REVIEW_PROMPT


@pytest.fixture
def skill_roots(tmp_path, monkeypatch):
    home, shared = tmp_path / "home", tmp_path / "shared"
    (home / "skills" / "local-skill").mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")
    (shared / "shared-skill").mkdir(parents=True)
    body = "---\nname: {0}\ndescription: d\n---\n\nIt takes a few seconds.\n"
    (home / "skills" / "local-skill" / "SKILL.md").write_text(body.format("local-skill"), encoding="utf-8")
    (shared / "shared-skill" / "SKILL.md").write_text(body.format("shared-skill"), encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_SHARED_SKILLS", str(shared))
    return home, shared


def _patch(name):
    return {"action": "patch", "name": name, "old_string": "a few seconds", "new_string": "about 200 s"}


def _plugin_hook():
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eh_plugin_skill_mode_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.refuse_tool_call


def _set_mode(skill, mode, *, admin=True):
    from agent_runtime.serve_methods import RpcContext, serve_rpc
    from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller

    context = RpcContext() if admin else RpcContext(caller=RpcCaller(
        kind=CALLER_DEVICE, device_id="d" * 64, device_tier="console"))
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method="runtime.skills.mode.set",
                                         params={"profile": "default", "skill": skill, "mode": mode}), context)


# Mutation: a skill with no ``edit`` key reads auto (``skill_mode``'s fallback) -> the person's shared skill is
# written; drop the ``is_curator_managed`` fallback -> the agent's own skill is refused.
def test_an_agent_write_to_a_manual_skill_is_refused_until_the_person_sets_it_auto(skill_roots, monkeypatch):
    import hermes_constants
    from tools import skill_usage

    monkeypatch.setattr(hermes_constants, "_default_hermes_root_memo", None, raising=False)
    _home, shared = skill_roots
    hook = _plugin_hook()
    refused = hook(tool_name="skill_manage", args=_patch("shared-skill"))
    assert refused["action"] == "block" and "manual" in refused["message"]
    skill_usage.mark_agent_created("local-skill")
    assert hook(tool_name="skill_manage", args=_patch("local-skill")) is None
    assert hook(tool_name="skill_manage", args={"action": "create", "name": "new-skill", "content": "x"}) is None

    assert "error" in _set_mode("shared-skill", "auto", admin=False)
    assert _set_mode("shared-skill", "auto")["result"]["mode"] == "auto"
    assert "edit: auto" in (shared / "shared-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert hook(tool_name="skill_manage", args=_patch("shared-skill")) is None
    assert _set_mode("shared-skill", "manual")["result"]["mode"] == "manual"
    assert hook(tool_name="skill_manage", args=_patch("shared-skill"))["action"] == "block"


# Mutation: answer ``_mark_or_refuse`` for a file tool without asking the mode -> every refusal here is None.
def test_an_agents_file_tools_are_refused_on_a_manual_skill_too(skill_roots, team_skill, tmp_path, monkeypatch):
    import hermes_constants

    monkeypatch.setattr(hermes_constants, "_default_hermes_root_memo", None, raising=False)
    home, shared = skill_roots
    team, _pointer, own = team_skill
    subprocess.run(["git", "init", "-q", str(team.parents[3])], check=True)
    hook, manual = _plugin_hook(), shared / "shared-skill"
    link = tmp_path / "link"
    link.symlink_to(manual)
    sibling = home / "profiles" / "other" / "skills" / "review"
    project = tmp_path / "project" / "a-skill"
    for place in (sibling, project):
        place.mkdir(parents=True)
        (place / "SKILL.md").write_text("---\nname: x\n---\nx\n", encoding="utf-8")

    def asked(path, tool="write_file"):
        return hook(tool_name=tool, args={"path": str(path), "content": "x"})

    v4a = "*** Begin Patch\n*** Update File: {0}\n@@\n-x\n+y\n*** End Patch"
    refused = [asked(manual / "SKILL.md"), asked(manual / "notes" / "new.md"), asked(link / "SKILL.md"),
               asked(manual / "SKILL.md", "patch"), asked(team / "SKILL.md"), asked(sibling / "SKILL.md"),
               hook(tool_name="patch", args={"mode": "patch", "patch": v4a.format(manual / "SKILL.md")})]
    assert all(answer and "manual" in answer["message"] for answer in refused), refused
    # An agent's own skill, a skill that does not exist yet and a project that holds a SKILL.md are written.
    assert [asked(own / "SKILL.md"), asked(shared / "new" / "SKILL.md"), asked(project / "SKILL.md")] == [None] * 3


@pytest.fixture
def team_skill(skill_roots):
    """A shared workspace's skill, and an own one of the same name that the agent made itself: ``(folder, pointer, own)``."""
    from agent_runtime.realm_git import realm_skills_dir
    from agent_runtime.store import RealmStore
    from tools import skill_usage

    home, _shared = skill_roots
    realm = RealmStore().create(name="Team")
    folder, own = realm_skills_dir(realm) / "review", home / "skills" / "review"
    for place in (folder, own):
        place.mkdir(parents=True)
        (place / "SKILL.md").write_text("---\nname: review\ndescription: d\n---\n\nIt takes a few seconds.\n", encoding="utf-8")
    skill_usage.mark_agent_created("review")
    return folder, f"realm/{realm.id}/review", own


def _write(change):
    """What an agent's ``skill_manage`` call comes to: the refusal, or the tool's answer."""
    from tools.skill_manager_tool import skill_manage

    refused = _plugin_hook()(tool_name="skill_manage", args=change)
    return refused["message"] if refused else json.loads(skill_manage(**change))


def test_a_shared_workspaces_skill_is_written_only_when_its_own_mode_is_auto(team_skill):
    from agent_runtime.agents import AgentStore
    from agent_runtime.realm_git import skill_folder_content
    from agent_runtime.realm_kit import agent_wrote
    from agent_runtime.skill_review import fold_review_timing
    from agent_runtime.skills import skill_pointer_scope, skill_pointers
    from agent_runtime.vocabulary import AgentPersona

    folder, pointer, own = team_skill
    realm_id = pointer.split("/")[1]
    subprocess.run(["git", "init", "-q", str(folder.parents[3])], check=True)
    manifest, before = folder / "SKILL.md", (own / "SKILL.md").read_text(encoding="utf-8")
    AgentStore().save(AgentPersona(id="qa", display_name="QA", role="qa", hermes_profile="default", skills=[pointer]))
    with skill_pointer_scope(skill_pointers([pointer])):
        # The own skill of that name is the agent's to change; the shared one is not, and says so.
        assert "manual" in _write(_patch("review"))
        assert "error" in _set_mode("review", "auto", admin=False)
        assert _set_mode("review", "auto")["result"]["mode"] == "auto"
        assert "edit: auto" in manifest.read_text(encoding="utf-8")
        assert _write(_patch("review"))["success"] is True
        fold_review_timing(tool_name="skill_manage", args=_patch("review"))
        assert "about 200 s" in manifest.read_text(encoding="utf-8")
        assert agent_wrote(realm_id, "review", skill_folder_content(folder))  # so the question names the agent
        assert _set_mode(pointer, "manual")["result"] == {"profile": "default", "skill": "review", "mode": "manual"}
        assert "manual" in _write(_patch("review"))
    assert (own / "SKILL.md").read_text(encoding="utf-8") == before
    assert _write(_patch("review"))["success"] is True  # an agent that points at none has its own


@pytest.mark.parametrize("case", ["delete", "review", "approval", "link", "secret", "two of the name"])
def test_what_an_agent_never_does_to_a_shared_skill_set_to_auto(team_skill, skill_roots, tmp_path, case):
    from agent_runtime.skills import skill_pointer_scope, skill_pointers
    from tools import skill_provenance

    folder, pointer, own = team_skill
    manifest, outside = folder / "SKILL.md", tmp_path / "outside.md"
    text = manifest.read_text(encoding="utf-8").replace("description: d", "description: d\nedit: auto")
    manifest.write_text(text, encoding="utf-8")
    pointers, change, origin = [pointer], _patch("review"), "foreground"
    if case == "delete":
        change = {"action": "delete", "name": "review"}
    elif case == "review":
        origin = skill_provenance.BACKGROUND_REVIEW
    elif case == "approval":
        (skill_roots[0] / "config.yaml").write_text("skills: {write_approval: true}\n", encoding="utf-8")
    elif case == "link":
        manifest.rename(outside)
        manifest.symlink_to(outside)
    elif case == "secret":
        (folder / "notes.md").write_text('api_key = "sk-test-secret-value-123456"', encoding="utf-8")
    else:
        pointers.append("local/review")
    token = skill_provenance.set_current_write_origin(origin)
    try:
        with skill_pointer_scope(skill_pointers(pointers)):
            answer = _write(change)
    finally:
        skill_provenance.reset_current_write_origin(token)
    if case == "review":
        # The guard speaks, not upstream's read-before-write one, which a review that read the skill passes.
        assert isinstance(answer, str)
    assert isinstance(answer, str) or answer["success"] is False
    assert manifest.read_text(encoding="utf-8") == text and "a few seconds" in (own / "SKILL.md").read_text(encoding="utf-8")
