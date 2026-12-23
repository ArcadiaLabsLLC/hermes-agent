"""The harness agents' background review: prompts without the always-write push, measured timings,
and an agent's write refused on a skill set to manual (RT-REVIEW-WRITE-BIAS-UPSTREAM, RT-CURATOR-COST-FROM-TURN-RECORD,
RT-END-SKILL-REVIEW-STAGES-SKILL-WRITES-THROUGH-UPSTREAMS-WRITE-APPROVAL).

Each test names the mutation that kills it (recorded in the landing commit).
"""

from __future__ import annotations

import json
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
