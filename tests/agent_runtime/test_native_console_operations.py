"""Paired-device twins use the same stores/guards without global stdout capture."""
from tests.agent_runtime.test_operator_session_models import placed_agent, qa_persona  # noqa: F401 (fixtures)
from agent_runtime.serve_methods import RpcContext
from agent_runtime.rpc_methods import console_operations as rpc
from agent_runtime.serve_methods import method_tier
from agent_runtime.serve_methods import ERR_INVALID_PARAMS


def test_native_instance_model_persists_and_refuses_malformed_params(placed_agent, capsys):
    from agent_runtime.agents import PersonaInstanceStore
    identifier = placed_agent["persona_instance_id"]
    reply = rpc.instance_model("write", {"persona_instance_id":identifier,
                                        "model":"paired-model", "reasoning_effort":"high"})
    assert "result" in reply, reply
    stored = PersonaInstanceStore().get(identifier)
    assert (stored.model, stored.reasoning_effort) == ("paired-model", "high")
    assert not capsys.readouterr().out
    invalid = rpc.instance_model("bad", {"persona_instance_id":identifier, "use_default":"yes"})
    assert invalid["error"]["code"] == ERR_INVALID_PARAMS
    assert PersonaInstanceStore().get(identifier).model == "paired-model"
    assert method_tier("runtime.persona.instance.set_model") == "console"


def test_native_read_twins_use_public_owners_and_honest_misses(monkeypatch):
    from agent_runtime import prompt_observability
    monkeypatch.setattr(prompt_observability, "load_persisted_context_row", lambda key: None)
    monkeypatch.setattr(prompt_observability, "skills_catalog_by_hash", lambda key, materialize: [{"name":"safe"}])
    missing = rpc.prompt_context("p", {"context_id": "gone"}, context=RpcContext())["result"]
    assert missing == {"found": False, "context_id": "gone"}
    assert rpc.instance_detail("i", {"instance_id":"gone"})["result"]["found"] is False
    assert rpc.skills_catalog("s", {"content_hash":"catalog"}, context=RpcContext())["result"] == {
        "hash":"catalog", "found":True, "skills":[{"name":"safe"}]}
    assert method_tier("runtime.prompt_context.show") == "console"
    assert method_tier("runtime.persona.instance.detail") == "read"
    assert method_tier("runtime.skills.catalog") == "read"


def test_an_answer_too_large_to_show_is_refused(monkeypatch):
    from agent_runtime import prompt_observability
    # MUTATION: drop the size check in console_operations._operation and the whole catalog is answered.
    monkeypatch.setattr(prompt_observability, "skills_catalog_by_hash",
                        lambda key, materialize: [{"name": "x" * (900 * 1024)}])
    reply = rpc.skills_catalog("s", {"content_hash": "catalog"}, context=RpcContext())
    assert "result" not in reply and reply["error"]["code"] == 4130


def test_persona_model_is_written_to_the_agents_profile(qa_persona, capsys, monkeypatch):
    from dataclasses import replace
    from agent_runtime.agents import AgentStore
    from agent_runtime.agent_readiness import persona_profile_model
    from hermes_cli.model_switch import ModelSwitchResult
    from hermes_cli.profiles import create_profile
    monkeypatch.setattr("hermes_cli.model_switch.switch_model", lambda **kwargs: ModelSwitchResult(
        success=True, new_model=kwargs["raw_input"], target_provider=kwargs["current_provider"] or "openai-codex",
        api_mode="codex_responses", is_global=True))
    create_profile("qa")  # the agent's model is held by its profile (owner 2026-12-20)
    AgentStore().save(replace(qa_persona, hermes_profile="qa"))
    result = rpc.persona_model("model", {"persona_id":qa_persona.id, "model":"inherited"})
    assert "result" in result, result
    assert persona_profile_model(AgentStore().get(qa_persona.id)).model == "inherited"
    assert not capsys.readouterr().out


def test_device_authorization_cannot_bypass_console_tier():
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.serve_methods import RpcContext
    from agent_runtime.vocabulary import UNKNOWN_CALLER
    frame = {"jsonrpc":"2.0", "id":"gate", "method":"runtime.persona.instance.set_model",
             "params":{"persona_instance_id":"missing", "model":"x"}}
    denied = serve_rpc.handle_request(frame, context=RpcContext(caller=UNKNOWN_CALLER))
    assert "error" in denied
    from agent_runtime.vocabulary import REASON_SCOPE_DENIED
    assert denied["error"]["data"]["reason"] == REASON_SCOPE_DENIED
