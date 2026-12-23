"""The persona index, the next-turn refresh, and installed skill discovery at the model door."""

import json
import shutil
from pathlib import Path

import pytest

from agent.skills_index_delta import index_entries
from agent_runtime.install_roots import get_shared_skills_dir
from hermes_constants import get_hermes_home
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.e2e.core.history._helpers import NO_BACKGROUND_REVIEW, OFFLINE_CONFIG
from tests.fakes.fake_llm_provider import FakeLLMServer, write_hermes_home


pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")


def skill(root: Path, name: str, description: str = "An installed skill.", metadata: str = "") -> Path:
    manifest = root / "ops" / name / "SKILL.md"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(f"---\nname: {name}\ndescription: {description}\n{metadata}---\nBody of {name}.\n", encoding="utf-8")
    return manifest


def system(request):
    return next(message["content"] for message in request["messages"] if message["role"] == "system")


@pytest.mark.timeout(180)  # a real gateway start and three turns
def test_persona_selection_search_and_assignment_refresh_reach_the_model(persona_turns):  # noqa: F811
    # Killing mutations: bypass the chosen build, hide unchosen skills from
    # installed search, or drop the session refresh request.
    from agent_runtime.agents import AgentStore

    authority, model, persona = persona_turns
    names = [f"skill-{n:02}" for n in range(19)]
    for name in names:
        skill(get_shared_skills_dir(), name)
    skill(get_shared_skills_dir(), "harness-runtime-model", metadata=(
        "metadata:\n  hermes:\n    surfaces: [mission_chat]\n    modes: [standard]\n"
    ))
    model.script = [
        {"tool": "skill_search", "args": {"query": "skill-03", "source": "installed"}},
        {"tool": "skill_view", "args": {"name": "ops/skill-03"}},
    ]
    chat = None
    for assigned in (["local/skill-00", "local/skill-01", "local/skill-02"], ["local/skill-04"], ["local/skill-04"]):
        persona.skills = assigned
        AgentStore().save(persona)
        chat = authority.turn(session_id=chat).session_id
    calls = model.requests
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
    from agent_runtime.realm_git import realm_skills_dir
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


def test_a_changed_skill_is_seen_by_the_next_message():
    """The next message walks no folder for a skill that is where it was, and still never lists an old one."""
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.skills import bind_persona_skill_selection, skill_pointer_scope, skill_pointers, walk_pointed_folders

    shared = get_shared_skills_dir()
    agent = SimpleNamespace(valid_tool_names={"skill_view"}, platform="tool")

    def listed():
        bind_persona_skill_selection(agent)
        return _skills_prompt(agent)

    winds = skill(shared, "winds", "Reads the wind")
    skill(shared, "tides", "Reads the tide")
    with skill_pointer_scope(skill_pointers(["local/tides", "local/winds", "local/later"])):
        assert set(index_entries(listed())) == {"tides", "winds"}
        skill(shared, "tides", "Reads the tide tables")
        winds.parent.rename(shared / "moved-here")
        skill(shared, "later", "Came later")
        prompt = listed()
        assert set(index_entries(prompt)) == {"tides", "winds", "later"} and "tide tables" in prompt
        shutil.rmtree(shared / "moved-here")
        skill(shared / "sea", "tides", "Another of the name")
        walk_pointed_folders().join(5)  # what a turn starts once it answered
        assert set(index_entries(listed())) == {"later"}


def test_a_skill_folder_that_cannot_be_read_ends_no_turn(monkeypatch):
    from agent_runtime.skills import resolve_skill_pointer, skill_pointer_scope, skill_pointers, walk_pointed_folders

    from agent_runtime.skills import root_registry

    manifest = skill(get_shared_skills_dir(), "tides")
    (pointer,) = skill_pointers(["local/tides"])
    assert resolve_skill_pointer(pointer).candidate.skill_md == manifest

    def gone(_root):
        raise PermissionError("the share is gone")

    with skill_pointer_scope([pointer]), monkeypatch.context() as patched:
        patched.setattr(root_registry, "_skill_root_signature", gone)
        walk_pointed_folders().join(5)
    # MUTATION: keep the last walk after a failed one and this is not None.
    assert root_registry.last_registry(get_shared_skills_dir()) is None
    assert resolve_skill_pointer(pointer, for_turn=True).candidate.skill_md == manifest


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


def test_realm_only_skill_view_uses_the_same_pointer_as_the_index():
    from types import SimpleNamespace

    from agent.system_prompt import _skills_prompt
    from agent_runtime.realm_git import realm_skills_dir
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
    from agent_runtime.turn_run.operator_turn_policy import prepare_persona_skill_prompt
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
