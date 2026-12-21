"""Native instance inspection preserves account, profile and transcript ownership."""

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.messages import NewMessage
from agent_runtime.upstream_doors import session_store
from contextlib import closing
from dataclasses import replace
import json
import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.chat_turn import transition_mission_chat_turn
from agent_runtime.chats import persona_chat_root_lease
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import resolve_conversation_chat_scope
from agent_runtime.chats import default_persona_session_db, persona_session_db_for
from agent_runtime.chats.sessions.persona_chat_session import persist_chat_model_override
from agent_runtime.agents import AgentStore
from hermes_cli import profiles
from hermes_constants import get_hermes_home
from tests.agent_runtime.test_serve_rpc_open_chat import (
    PERSONA, WORKSPACE, _call, qa_persona, placed_agent,
)
from tests.agent_runtime.test_instance_conversation_owner import chat_head, OWNER, OTHER
from tests.agent_runtime.test_skill_inspection import put_skill


def target(instance, persona=PERSONA):
    session = _call(dict(persona_id=persona, persona_instance_id=instance,
        new_session=True, idempotency_key=f"inspect-{instance}", client_scope=OWNER))["result"]
    return dict(install_id=ensure_install_identity(roots.store_root()).install_id,
                workspace_id=WORKSPACE, persona_id=persona, persona_instance_id=instance,
                session_id=session["session_id"], client_scope=OWNER)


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
    with closing(default_persona_session_db()) as db:
        persist_chat_model_override(session_db=db, session_id=params["session_id"],
            override={"provider": "anthropic", "model": "chat-model", "source": "session"})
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
    with closing(default_persona_session_db()) as db:
        assert session_record_row(db, params["session_id"]) == before
    assert instances.get(instance.id) == expected_instance


def test_skills_use_the_named_profile_and_durable_session_evidence(placed_agent, tmp_path, monkeypatch):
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
    with closing(persona_session_db_for(resolve_conversation_chat_scope(session_id=params["session_id"]))) as db:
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
    transition_mission_chat_turn(session_id=params["session_id"], client_message_id="in-progress",
        turn_id="in-progress", write_ahead=True, elements=[], metadata={"root_chat_session_id": params["session_id"]})
    with persona_chat_root_lease(params["session_id"]):  # a running turn is its root's held lease
        assert not inspect("skills", {**params, "operation": "history"})["result"]["historyComplete"]
    assert inspect("skills", {**targets[1], "operation": "history"})["result"]["loaded"] == []


@pytest.mark.xfail(strict=True, reason=(
    "row RT-PKG-READING-AN-AGENTS-MEMORY-WRITES-NOTHING-TO-ITS-PROFILE: the memory read loads config writably "
    "(tools.memory_tool.load_on_disk_store -> load_config -> ensure_hermes_home) and lays out the profile skeleton"))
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
