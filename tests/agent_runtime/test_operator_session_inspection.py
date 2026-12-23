"""Native instance inspection preserves account, profile and transcript ownership."""

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.messages import NewMessage
from agent_runtime.upstream_doors import session_store
from contextlib import closing
from dataclasses import replace
import json
import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import chat_store_home
from agent_runtime.agents import AgentStore
from hermes_cli import profiles
from hermes_constants import get_hermes_home
from tests.agent_runtime.placed_agent import PERSONA, WORKSPACE, qa_persona, placed_agent, chat_head, OWNER, OTHER  # noqa: F401  (fixtures)
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_instance_history import create
from tests.agent_runtime.test_skill_inspection import put_skill


def target(instance, persona=PERSONA):
    return dict(install_id=ensure_install_identity(roots.store_root()).install_id,
                workspace_id=WORKSPACE, persona_id=persona, persona_instance_id=instance,
                session_id=create({"persona_instance_id": instance}, "inspect", persona=persona), client_scope=OWNER)


def inspect(operation, params, caller=None):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="inspect",
        method=f"runtime.operator.conversation.{operation}", params=params),
        context=serve_rpc.RpcContext(caller=caller or LOCAL_CONSOLE))


def test_settings_read_the_existing_override_without_mutation_or_cross_owner_access(placed_agent):
    params = target(placed_agent["persona_instance_id"])
    from tests.agent_runtime.persona_samples import hold_model

    # The agent's model is its profile's (owner 2026-12-20).
    hold_model(AgentStore().get(PERSONA).hermes_profile, model="agent-model", provider="openai")
    instances = PersonaInstanceStore()
    instance = instances.get(params["persona_instance_id"])
    instances.update(replace(instance, model="instance-model"))
    expected_instance = instances.get(instance.id)
    initial = inspect("settings", params)
    assert "result" in initial, initial
    assert initial["result"]["model"]["effective_model"] == "instance-model"
    with closing(chat_store()) as db:
        db.sessions.patch_model_config(params["session_id"], {"mission_control_chat_model_override": {
            "provider": "anthropic", "model": "chat-model", "source": "session"}})
        before = session_record_row(db, params["session_id"])
    result = inspect("settings", params)["result"]
    assert result["client_scope"] == OWNER
    assert result["model"]["effective_model"] == "chat-model"
    assert result["model"]["effective_provider"] == "anthropic"
    assert result["model"]["agent_model"] == "instance-model"
    assert result["model"]["default_model"] == "agent-model"
    assert result["usage"]["total_tokens"] == 0
    for operation, extra in (("settings", {}), ("skills", {"operation": "list"}),
                              ("skills", {"operation": "history"})):
        refused = inspect(operation, {**params, **extra, "client_scope": OTHER})
        assert refused["error"]["data"]["reason"] == "conversation_owner_changed"
        refused = inspect(operation, {**params, **extra, "install_id": "other"})
        assert refused["error"]["data"]["reason"] == "installation_changed"
        assert "error" in inspect(operation, {**params, **extra}, UNKNOWN_CALLER)
    with closing(chat_store()) as db:
        assert session_record_row(db, params["session_id"]) == before
    assert instances.get(instance.id) == expected_instance


def test_skills_use_the_named_profile_and_durable_session_evidence(
        placed_agent, recorded_owner, tmp_path, monkeypatch):  # noqa: F811
    from agent.skill_utils import PROJECT_SKILLS_SUBDIRS

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    native_home = get_hermes_home()
    personas = AgentStore()
    source = personas.get(PERSONA)
    targets = []
    for name in ("alpha", "beta"):
        home = profiles._get_profiles_root() / name
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("{}\n", encoding="utf-8")
        put_skill(home, name, f"Complete {name} instructions\nLast line")
        persona = replace(source, id=name, hermes_profile=name)
        personas.save(persona)
        created = serve_rpc.handle_request(dict(jsonrpc="2.0", id="create",
            method="runtime.agent.place", params=dict(persona_id=name, workspace_id=WORKSPACE,
            position=[2.0, 3.0], idempotency_key=name)))
        assert "result" in created, created
        targets.append(target(created["result"]["persona_instance_id"], persona=name))
    for params, other in ((targets[0], "beta"), (targets[1], "alpha"), (targets[0], "beta")):
        name = params["persona_id"]
        result = inspect("skills", {**params, "operation": "list"})
        assert "result" in result, result
        ids = {row["id"] for row in result["result"]["skills"]}
        assert name in ids and other not in ids
        detail = inspect("skills", {**params, "operation": "detail", "skill_id": name})["result"]["skill"]
        assert detail["content"].replace("\r\n", "\n").endswith(f"Complete {name} instructions\nLast line")
        assert detail["source"] == "profile_local"
        assert get_hermes_home() == native_home
        assert not (profiles.get_profile_dir(name) / "skills" / ".usage.json").exists()
        assert "error" in inspect("skills", {**params, "operation": "detail", "skill_id": "../config.yaml"})
    params = targets[0]
    from agent_runtime.vocabulary import render_skill_preload_envelope

    workspace = tmp_path / "project"
    (workspace / ".git").mkdir(parents=True)
    project_skill = workspace / PROJECT_SKILLS_SUBDIRS[0] / "workspace-review" / "SKILL.md"
    project_skill.parent.mkdir(parents=True)
    project_skill.write_text("---\nname: workspace-review\ndescription: Review project code\n---\nRead and review code.",
                             encoding="utf-8")
    (profiles.get_profile_dir("alpha") / "config.yaml").write_text(json.dumps({"skills": {
        "trusted_project_dirs": [str(workspace)]}}), encoding="utf-8")
    # A created agent's chat lives in its own profile's head (chat-head plan §7.2 decision 8 (a)).
    with closing(chat_store(chat_store_home(params["session_id"]))) as db:
        session_store(db).sessions.update_cwd(params["session_id"], str(workspace))
        db.messages.append(params['session_id'], NewMessage.from_live(dict(tool_calls=[{'id': 'load-one', 'type': 'function', 'function': {'name': 'skill_view', 'arguments': json.dumps({'name': 'alpha'})}}], role='assistant', content='')))
        db.messages.append(
            params["session_id"],
            NewMessage(tool_call_id="load-one", role="tool", content=json.dumps({"success": True})),
        )
        db.messages.append(
            params["session_id"],
            NewMessage(
                role="user",
                content="Use this skill\n\n"
                + render_skill_preload_envelope(
                    skill_names=["composer-review"], skill_preload_content="Active for this session"
                ),
            ),
        )
        db.messages.append(params["session_id"], NewMessage(role="assistant", content="Done"))
        db.messages.append(
            params["session_id"], NewMessage(role="user", content="Follow up without another skill selection")
        )
    assert inspect("skills", {**params, "operation": "detail", "skill_id": "workspace-review"})["result"]["skill"]["content"].endswith("Read and review code.")
    assert "error" in inspect("skills", {**targets[1], "operation": "detail", "skill_id": "workspace-review"})
    history = inspect("skills", {**params, "operation": "history"})["result"]
    assert history["loaded"] == [{"id": "alpha", "count": 1}, {"id": "composer-review", "count": 1}]
    assert history["historyComplete"] and history["preloadHistoryIncluded"]
    assert inspect("skills", {**targets[1], "operation": "history"})["result"]["loaded"] == []
    recorded_owner.start(params["session_id"], chat_store_home(params["session_id"]))
    assert not inspect("skills", {**params, "operation": "history"})["result"]["historyComplete"]
    assert inspect("skills", {**targets[1], "operation": "history"})["result"]["loaded"] == []


def test_a_shared_workspaces_skill_is_listed_and_read_where_its_agent_points(placed_agent):
    """Eternia reads a skill's auto or manual mode here, so without its row the person has no switch for it."""
    from agent_runtime.realm_git import realm_skills_dir
    from agent_runtime.store import RealmStore

    realm, personas = RealmStore().create(name="Team"), AgentStore()
    put_skill(get_hermes_home(), "review", "this computer's own")
    manifest = realm_skills_dir(realm) / "review" / "SKILL.md"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("---\nname: review\ndescription: The team's.\nedit: auto\n---\nthe team's text", encoding="utf-8")
    params = target(placed_agent["persona_instance_id"])

    def review():
        (row,) = [row for row in inspect("skills", {**params, "operation": "list"})["result"]["skills"] if row["name"] == "review"]
        return inspect("skills", {**params, "operation": "detail", "skill_id": row["id"]})["result"]["skill"]["content"]

    assert "this computer's own" in review()
    personas.save(replace(personas.get(PERSONA), skills=[f"realm/{realm.id}/review"]))
    assert "the team's text" in review() and "edit: auto" in review()
    (get_hermes_home() / "skills" / "review" / "SKILL.md").unlink()
    # MUTATION: list without ``_with_shared`` and the team's skill has no row.
    assert "the team's text" in review()


def test_memory_reads_the_named_profile_store_and_pending_writes_without_mutation(placed_agent, tmp_path, monkeypatch):  # health: allow F811 -- pytest injects the imported placed_agent fixture by parameter name
    from approval import write_approval
    from tools.memory_tool import ENTRY_DELIMITER

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    native_home = get_hermes_home()
    personas = AgentStore()
    source = personas.get(PERSONA)
    targets = {}
    for name, approval in (("alpha", True), ("beta", False)):
        home = profiles._get_profiles_root() / name
        (home / "memories").mkdir(parents=True)
        (home / "config.yaml").write_text(json.dumps({"memory": {"write_approval": approval,
            "memory_char_limit": 500}}), encoding="utf-8")
        (home / "memories" / "MEMORY.md").write_text(ENTRY_DELIMITER.join([f"{name} fact one", f"{name} fact two"]),
                                                     encoding="utf-8")
        personas.save(replace(source, id=name, hermes_profile=name, include_profile_memory=name == "alpha"))
        created = serve_rpc.handle_request(dict(jsonrpc="2.0", id="create", method="runtime.agent.place",
            params=dict(persona_id=name, workspace_id=WORKSPACE, position=[2.0, 3.0], idempotency_key=name)))
        assert "result" in created, created
        targets[name] = target(created["result"]["persona_instance_id"], persona=name)
    alpha_pending = profiles._get_profiles_root() / "alpha" / "pending" / "memory"
    alpha_pending.mkdir(parents=True)
    (alpha_pending / "0a1b2c3d.json").write_text(json.dumps({"id": "0a1b2c3d", "subsystem": "memory", "action": "add",
        "summary": "add to MEMORY.md: likes tea", "origin": "background_review", "created_at": 1.0,
        "payload": {"action": "add", "target": "memory", "content": "likes tea"}}), encoding="utf-8")
    def tree():
        # The agents' chat stores live in their profiles now (chat-head plan §7.2 decision 8 (a));
        # a read-only SQLite open may add its WAL sidecars, which are not the profile's content.
        return sorted(str(p) for p in profiles._get_profiles_root().rglob("*") if not p.name.startswith("state.db"))

    before = tree()
    alpha = inspect("memory", targets["alpha"])["result"]["memory"]
    beta = inspect("memory", targets["beta"])["result"]["memory"]
    assert alpha["on_lane"] is True and beta["on_lane"] is False
    assert alpha["stores"][0] == {"target": "memory", "enabled": True,
        "entries": ["alpha fact one", "alpha fact two"],
        "char_count": len(ENTRY_DELIMITER.join(["alpha fact one", "alpha fact two"])), "char_limit": 500}
    assert alpha["stores"][1]["target"] == "user" and alpha["stores"][1]["entries"] == []
    assert beta["stores"][0]["entries"] == ["beta fact one", "beta fact two"]
    assert alpha["write_approval"] == {"enabled": True, "pending": [{"id": "0a1b2c3d", "action": "add",
        "summary": "add to MEMORY.md: likes tea", "origin": "background_review", "created_at": 1.0,
        "target": "memory"}]}
    assert beta["write_approval"] == {"enabled": False, "pending": []}
    assert tree() == before
    assert write_approval.get_pending(write_approval.MEMORY, "0a1b2c3d") is None  # native home untouched
    assert get_hermes_home() == native_home
    refused = inspect("memory", {**targets["alpha"], "client_scope": OTHER})
    assert refused["error"]["data"]["reason"] == "conversation_owner_changed"
    assert "error" in inspect("memory", targets["alpha"], UNKNOWN_CALLER)
