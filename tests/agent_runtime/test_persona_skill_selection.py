"""The persona index, the next-turn refresh, and installed skill discovery at the model door."""

import json
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

from agent.skills_index_delta import index_entries
from agent_runtime.install_roots import get_shared_skills_dir
from hermes_constants import get_hermes_home
from tests.e2e.core.history._helpers import NO_BACKGROUND_REVIEW, OFFLINE_CONFIG
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall, write_hermes_home


pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")


def skill(root: Path, name: str, description: str = "An installed skill.", metadata: str = "") -> Path:
    manifest = root / "ops" / name / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(f"---\nname: {name}\ndescription: {description}\n{metadata}---\nBody of {name}.\n", encoding="utf-8")
    return manifest


def system(request):
    return next(message["content"] for message in request["messages"] if message["role"] == "system")


@pytest.mark.timeout(150)
def test_persona_selection_search_and_assignment_refresh_reach_the_model():
    # Killing mutations: bypass the chosen build, hide unchosen skills from
    # installed search, or drop the session refresh request.
    names = [f"skill-{n:02}" for n in range(19)]
    for name in names:
        skill(get_shared_skills_dir(), name)
    skill(get_shared_skills_dir(), "harness-runtime-model", metadata=(
        "metadata:\n  hermes:\n    surfaces: [mission_chat]\n    modes: [standard]\n"
    ))
    script = [
        ToolCall("skill_search", {"query": "skill-03", "source": "installed"}),
        ToolCall("skill_view", {"name": "ops/skill-03"}),
        Text("Found it."), Text("Refreshed."), Text("Unchanged."),
    ]
    with FakeLLMServer(script) as provider:
        write_hermes_home(get_hermes_home(), provider.base_url, extra_config=OFFLINE_CONFIG + NO_BACKGROUND_REVIEW)
        subprocess.run([sys.executable, "-c", textwrap.dedent("""
            from agent_runtime.agents import GPTPersonaRuntime
            from agent_runtime.chats import PersonaChatRuntimeRegistry
            from agent_runtime.vocabulary import AgentPersona

            persona = AgentPersona(id="dev", role="dev", display_name="Me", provider="custom",
                                   model="fake-model", api_mode="chat_completions", system_prompt_path="",
                                   skills=["local/skill-00", "local/skill-01", "local/skill-02"])
            runtime = GPTPersonaRuntime()
            history = []
            registry = PersonaChatRuntimeRegistry()
            try:
                for i, assigned in enumerate([persona.skills, ["local/skill-04"], ["local/skill-04"]]):
                    persona.skills = assigned
                    result = runtime.mission_chat_reply(
                        persona, f"Turn {i}", session_id="chosen", permission_session_id="chosen",
                        conversation_history=history, turn_id=f"chosen-{i}", persona_instance_id="personainst_me",
                        runtime_registry=registry, runtime_signature="stable",
                    )
                    assert result.profile_timing.get("resident_actor_reused") == int(i > 0), result.profile_timing
                    history = result.messages
            finally:
                registry.close()
        """)], timeout=120, check=True)
        calls = provider.main_requests()
    assert len(calls) == 5
    assert set(index_entries(system(calls[0]))) == {*names[:3], "harness-runtime-model"}
    assert 'skill_search(query="…", source="installed")' in system(calls[0])
    replies = [json.loads(message["content"]) for message in calls[2]["messages"] if message["role"] == "tool"]
    assert replies[0]["results"][0]["identifier"] == "ops/skill-03"
    assert replies[1]["success"] and "Body of skill-03." in replies[1]["content"]
    assert set(index_entries(system(calls[3]))) == {"skill-04", "harness-runtime-model"}
    assert system(calls[4]) == system(calls[3])


def test_selected_description_comes_from_the_pointed_realm_and_empty_is_scoped():
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.realms import realm_skills_dir
    from agent_runtime.skills import CORE_SKILL_POINTERS, bind_persona_skill_selection, skill_pointer_scope, skill_pointers
    from agent_runtime.store import RealmStore

    shared = get_shared_skills_dir()
    skill(shared, "ops-guide", "Local description")
    realm = RealmStore().create(name="Team")
    skill(realm_skills_dir(realm), "ops-guide", "Realm description")
    agent = SimpleNamespace(valid_tool_names={"skill_view", "skill_search"}, platform="tool")
    assert "Local description" in _skills_prompt(agent)
    with skill_pointer_scope(skill_pointers([f"realm/{realm.id}/ops-guide"])):
        bind_persona_skill_selection(agent)
        assert "Realm description" in _skills_prompt(agent)
        assert "Local description" not in _skills_prompt(agent)
        from tools.skills_tool import skill_view

        assert json.loads(skill_view("ops-guide"))["success"]
    with skill_pointer_scope(skill_pointers(["local/ops-guide", f"realm/{realm.id}/ops-guide"])):
        bind_persona_skill_selection(agent)
        assert index_entries(_skills_prompt(agent)) == {}
    with skill_pointer_scope(CORE_SKILL_POINTERS):
        bind_persona_skill_selection(agent)
        assert index_entries(_skills_prompt(agent)) == {}
        assert 'source="installed"' in _skills_prompt(agent)


def test_registered_plugin_skill_is_searchable_and_loadable(monkeypatch, tmp_path):
    from hermes_cli import plugins
    from agent_runtime.skills import skill_search
    from tools.skills_tool import skill_view

    manifest = skill(tmp_path, "plugin-guide", "Find the plugin guide")
    manager = plugins.PluginManager()
    manager._plugin_skills["example:plugin-guide"] = {
        "path": manifest, "description": "Find the plugin guide", "frontmatter": {},
    }
    monkeypatch.setattr(plugins, "discover_plugins", lambda: None)
    monkeypatch.setattr(plugins, "get_plugin_manager", lambda: manager)
    result = json.loads(skill_search("plugin-guide", source="installed"))
    assert result["results"][0]["identifier"] == "example:plugin-guide"
    assert json.loads(skill_view(result["results"][0]["identifier"]))["success"]


def test_core_obeys_manifest_and_hint_requires_both_tools():
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.skills import CORE_SKILL_POINTERS, bind_persona_skill_selection, skill_pointer_scope, skill_runtime_scope

    skill(get_shared_skills_dir(), "harness-runtime-model", metadata=(
        "metadata:\n  hermes:\n    surfaces: [mission_chat]\n    modes: [standard]\n"
    ))
    agent = SimpleNamespace(valid_tool_names={"skill_view", "skill_search"}, platform="tool")
    with skill_pointer_scope(CORE_SKILL_POINTERS):
        bind_persona_skill_selection(agent)
        with skill_runtime_scope(surface="mission_chat", root_node_mode=True):
            assert index_entries(_skills_prompt(agent)) == {}
            assert 'source="installed"' in _skills_prompt(agent)
        with skill_runtime_scope(surface="mission_chat"):
            agent.valid_tool_names.remove("skill_search")
            assert set(index_entries(_skills_prompt(agent))) == {"harness-runtime-model"}
            assert 'source="installed"' not in _skills_prompt(agent)
            agent.valid_tool_names = {"skill_search"}
            assert _skills_prompt(agent) == ""


def test_stale_prewarm_is_discarded_before_the_first_turn():
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.chat_turn.engine.operator_turn_policy import prepare_persona_skill_prompt
    from agent_runtime.skills import persona_skills_prompt
    from agent_runtime.chat_turn.warmup.prewarmed_system_prompt import (
        stash_prewarmed_system_prompt, take_prewarmed_system_prompt,
    )
    from agent_runtime.skills import bind_persona_skill_selection, skill_pointer_scope, skill_pointers

    shared = get_shared_skills_dir()
    skill(shared, "previous")
    skill(shared, "current")
    agent = SimpleNamespace(valid_tool_names={"skill_search", "skill_view"}, platform="tool")
    agent._build_system_prompt = lambda _: _skills_prompt(agent)
    with skill_pointer_scope(skill_pointers(["local/previous"])):
        bind_persona_skill_selection(agent)
        assert stash_prewarmed_system_prompt(agent, "Same caller context", {}, render_selection=persona_skills_prompt)
    with skill_pointer_scope(skill_pointers(["local/current"])):
        prepare_persona_skill_prompt(agent)
        assert take_prewarmed_system_prompt(agent, "Same caller context", [], lambda *_: True) is None
        assert set(index_entries(_skills_prompt(agent))) == {"current"}


def test_realm_only_skill_view_uses_the_same_pointer_as_the_index():
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.realms import realm_skills_dir
    from agent_runtime.skills import bind_persona_skill_selection, skill_pointer_scope, skill_pointers
    from agent_runtime.store import RealmStore
    from tools.skills_tool import skill_search_dirs, skill_view

    realm = RealmStore().create(name="Team")
    skill(realm_skills_dir(realm), "realm-guide")
    get_hermes_home().joinpath("skills").rmdir()
    assert skill_search_dirs()[0] == []
    agent = SimpleNamespace(valid_tool_names={"skill_view", "skill_search"}, platform="tool")
    with skill_pointer_scope(skill_pointers([f"realm/{realm.id}/realm-guide"])):
        bind_persona_skill_selection(agent)
        assert set(index_entries(_skills_prompt(agent))) == {"realm-guide"}
        view = json.loads(skill_view("realm-guide"))
        assert view["success"] and "Body of realm-guide." in view["content"]


def test_reopened_session_refreshes_its_stored_index_once():
    from agent_runtime.chat_turn.engine.operator_turn_policy import prepare_persona_skill_prompt
    from agent_runtime.skills import skill_pointer_scope, skill_pointers
    from persistence_assembly import open_persistence, profile_scope
    from run_agent import AIAgent
    from tests.fixtures.storage_seed import seed_session

    shared = get_shared_skills_dir()
    skill(shared, "before")
    skill(shared, "after")
    home = get_hermes_home()
    with FakeLLMServer() as server:
        write_hermes_home(home, server.base_url, extra_config=OFFLINE_CONFIG + NO_BACKGROUND_REVIEW)
        with open_persistence(profile_scope(home=home)) as store:
            seed_session(store, "reopen", "whatsapp")
            history = []
            for i, name in enumerate(("before", "after", "after")):
                with skill_pointer_scope(skill_pointers([f"local/{name}"])):
                    agent = AIAgent(
                        provider="custom", base_url=server.base_url, api_key="sk-fake-e2e",
                        model="fake-model", platform="whatsapp", quiet_mode=True, enabled_toolsets=["skills"],
                        session_id="reopen", session_db=store, persistence=store,
                    )
                    try:
                        prepare_persona_skill_prompt(agent, conversation_history=history)
                        history = agent.run_conversation("Hello", conversation_history=history)["messages"]
                    finally:
                        agent.close()
                assert set(index_entries(system(server.main_requests()[-1]))) == {name}
                assert store.sessions.prompt_refresh_epoch("reopen") == int(i > 0)
