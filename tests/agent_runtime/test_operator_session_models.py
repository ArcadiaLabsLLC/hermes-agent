"""Model selection shares native storage and refuses unsettled execution."""
from contextlib import closing
import json
import logging
import urllib.error

import pytest

from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
from agent_runtime.chat_turn_reservations import reserve_chat_turn
from agent_runtime.mission_chat_turns import persist_mission_chat_turn
from agent_runtime.persona_assignments import PersonaInstanceStore
from agent_runtime.persona_chat_continuity.lease import persona_chat_root_lease
from agent_runtime.persona_chat_continuity.clarify_tickets import PersonaChatClarifyTicketStore
from agent_runtime.persona_chat_durability import default_persona_session_db
from agent_runtime.persona_chat_session import (
    _chat_model_override_from_config, _resolve_turn_model_selection, _session_model_config,
)
from agent_runtime.session_model_catalog import model_key
from hermes_cli import models as hermes_models
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, _call, qa_persona, placed_agent
from tests.agent_runtime.test_instance_conversation_owner import chat_head, OWNER, OTHER

PROVIDER = "custom:test-endpoint"

@pytest.fixture
def catalog(monkeypatch):
    from hermes_cli import inventory as model_inventory
    from hermes_constants import get_hermes_home

    home = get_hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text(json.dumps({"providers": {"test-endpoint": {
        "name": "Test endpoint", "base_url": "http://127.0.0.1:1/v1",
        "key_env": "TEST_ENDPOINT_API_KEY", "discover_models": False,
        "models": {"first": {}, "second": {}},
    }}}), encoding="utf-8")
    (home / ".env").write_text("TEST_ENDPOINT_API_KEY=isolated-test-key\n", encoding="utf-8")
    monkeypatch.setattr(model_inventory, "_prewarm_pricing_async", lambda *args, **kwargs: None)
    monkeypatch.setattr(hermes_models, "_urlopen_model_catalog_request",
                        _refuse_closed_port(hermes_models._urlopen_model_catalog_request))


def _refuse_closed_port(real):
    """Raise the refusal a connect to the endpoint's closed port gets, without the connect.

    Windows answers a loopback connect to a closed port only after its SYN retries, ~2.4 s each;
    the 35 validation probes of this file were a third of its wall time. Other URLs stay real."""

    def opener(req, *, timeout, **kwargs):
        if req.full_url.startswith("http://127.0.0.1:1/"):
            raise urllib.error.URLError(ConnectionRefusedError(10061, "connection refused (closed test port)"))
        return real(req, timeout=timeout, **kwargs)

    return opener


def choose(params, name="first", scope="conversation"):
    return inspect("model.select", {**params, "model_id": model_key(PROVIDER, name), "scope": scope})


def inherit(params):
    return inspect("model.select", {**params, "scope": "conversation", "use_agent_default": True})


def stored(params):
    with closing(default_persona_session_db()) as db:
        return _session_model_config(db, params["session_id"])


def test_model_controls_reuse_session_and_instance_defaults(placed_agent, catalog):
    params = target(placed_agent["persona_instance_id"])
    original = PersonaInstanceStore().get(params["persona_instance_id"])
    offered = inspect("models", params)["result"]["facts"]
    assert {row["id"] for row in offered["models"] if row["provider_id"] == PROVIDER} == {model_key(PROVIDER, x) for x in ("first", "second")}
    reply = choose(params)
    assert "result" in reply, reply
    assert reply["result"]["facts"]["current_model_id"] == model_key(PROVIDER, "first")
    assert stored(params)["client_scope"] == OWNER
    assert _chat_model_override_from_config(stored(params))["model"] == "first"
    assert PersonaInstanceStore().get(original.id) == original
    reply = choose(params, "second", "agent_default")
    assert "result" in reply, reply
    assert reply["result"]["facts"]["current_model_id"] == model_key(PROVIDER, "second")
    assert reply["result"]["facts"]["default_model_id"] == model_key(PROVIDER, "second")
    assert _chat_model_override_from_config(stored(params)) is None
    assert PersonaInstanceStore().get(original.id).model == "second"
    assert stored(params)["client_scope"] == OWNER


@pytest.mark.parametrize("protected", ["running", "outcome_unknown", "native_committed", "accepted", "lease", "question"])
@pytest.mark.parametrize("reset", [False, True])
def test_model_selection_cannot_change_unsettled_work(placed_agent, catalog, protected, reset):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    if protected == "accepted":
        with reserve_chat_turn(turn_request_id="queued", verb=CHAT_MESSAGE_METHOD,
                               session_scope=params["session_id"]) as receipt:
            receipt.mark_accepted({"turn_request_id": "queued"}, request_id="queued")
    elif protected == "question":
        PersonaChatClarifyTicketStore().mint(chat_session_id=params["session_id"],
            persona_instance_id=params["persona_instance_id"], persona_id=params["persona_id"])
    elif protected != "lease":
        persist_mission_chat_turn(session_id=params["session_id"], client_message_id="working",
            turn_id="working", state=protected, elements=[])
    if protected == "lease":
        with persona_chat_root_lease(params["session_id"]):
            reply = inherit(params) if reset else choose(params)
    else:
        reply = inherit(params) if reset else choose(params)
    assert reply["error"]["data"]["reason"] == "conversation_busy", reply
    assert stored(params) == before


def test_return_to_agent_default_clears_only_this_chat_and_preserves_permissions(placed_agent, catalog, caplog):
    from agent_runtime.chat_tools.tool_permissions import ChatToolPermissionStore
    from hermes_constants import get_hermes_home

    caplog.set_level(logging.INFO, logger="agent_runtime.persona_chat_session")
    params = target(placed_agent["persona_instance_id"])
    assert "result" in choose(params, "first", "agent_default")
    opened = _call(dict(persona_id=PERSONA, persona_instance_id=params["persona_instance_id"],
        new_session=True, idempotency_key="reset-other-chat", client_scope=OWNER))["result"]
    other = {**params, "session_id": opened["session_id"]}
    assert other["session_id"] != params["session_id"]
    assert "result" in choose(params, "second")
    assert "result" in choose(other, "second")
    permissions = ChatToolPermissionStore()
    permissions.set(persona_id=PERSONA, session_id=params["session_id"], mode="read_only",
                    reason="isolation regression", source="operator")
    permission = permissions.get(persona_id=PERSONA, session_id=params["session_id"])
    original = PersonaInstanceStore().get(params["persona_instance_id"])
    other_before = stored(other)
    profile_before = (get_hermes_home() / "config.yaml").read_bytes()

    for _ in range(2):
        result = inherit(params)
        assert "result" in result, result
        facts = result["result"]["facts"]
        assert facts["can_reset_model_override"] is True
        assert facts["model_is_default"] is True
        assert facts["current_model_id"] == facts["default_model_id"] == model_key(PROVIDER, "first")
        assert _chat_model_override_from_config(stored(params)) is None
        assert stored(params)["client_scope"] == OWNER
        assert PersonaInstanceStore().get(original.id) == original
        assert stored(other) == other_before
        assert permissions.get(persona_id=PERSONA, session_id=params["session_id"]) == permission
        assert (get_hermes_home() / "config.yaml").read_bytes() == profile_before
        assert next_turn(params)["effective_model"] == "first"
        assert next_turn(other)["effective_model"] == "second"
    assert receipts(caplog, "model_selection")[-1].endswith("outcome=applied saved=session_override_cleared")


def test_managed_installation_can_reset_chat_without_saving_an_agent_default(placed_agent, catalog, monkeypatch):
    params = target(placed_agent["persona_instance_id"])
    assert "result" in choose(params, "first", "agent_default")
    assert "result" in choose(params, "second")
    original = PersonaInstanceStore().get(params["persona_instance_id"])
    monkeypatch.setattr("hermes_cli.config.is_managed", lambda: True)
    reply = inherit(params)
    assert "result" in reply, reply
    assert reply["result"]["facts"]["can_save_model_default"] is False
    assert reply["result"]["facts"]["model_is_default"] is True
    assert _chat_model_override_from_config(stored(params)) is None
    assert PersonaInstanceStore().get(original.id) == original


@pytest.mark.parametrize("change", [
    {"model_id": model_key(PROVIDER, "first")}, {"scope": "agent_default"},
    {"use_agent_default": "true"}, {"use_agent_default": 1},
])
def test_invalid_inheritance_reset_moves_nothing(placed_agent, catalog, change):
    params = target(placed_agent["persona_instance_id"])
    assert "result" in choose(params, "first")
    before = stored(params)
    original = PersonaInstanceStore().get(params["persona_instance_id"])
    reply = inspect("model.select", {**params, "scope": "conversation", "use_agent_default": True, **change})
    assert reply["error"]["data"]["reason"] == "invalid_model_selection", reply
    assert stored(params) == before
    assert PersonaInstanceStore().get(original.id) == original


def test_reset_preserves_owner_install_and_console_authorization(placed_agent, catalog):
    from agent_runtime.serve.call_authorization import UNKNOWN_CALLER
    from agent_runtime.serve.call_authorization import REASON_SCOPE_DENIED

    params = target(placed_agent["persona_instance_id"])
    assert "result" in choose(params, "first")
    before = stored(params)
    for change, reason in (({"client_scope": OTHER}, "conversation_owner_changed"),
                           ({"install_id": "foreign"}, "installation_changed")):
        reply = inherit({**params, **change})
        assert reply["error"]["data"]["reason"] == reason
        assert stored(params) == before
    reply = inspect("model.select", {**params, "scope": "conversation", "use_agent_default": True}, caller=UNKNOWN_CALLER)
    assert reply["error"]["data"]["reason"] == REASON_SCOPE_DENIED
    assert stored(params) == before


def test_foreign_and_unoffered_choices_never_write(placed_agent, catalog):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    for change, expected in (({"client_scope": OTHER}, "conversation_owner_changed"),
                              ({"install_id": "changed"}, "installation_changed")):
        assert choose({**params, **change})["error"]["data"]["reason"] == expected
    assert choose(params, "unavailable")["error"]["data"]["reason"] == "model_unavailable"
    assert stored(params) == before


def test_real_catalog_is_read_without_minting_a_worker(placed_agent):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    reply = inspect("models", params)
    assert "result" in reply, reply
    assert isinstance(reply["result"]["facts"]["models"], list)
    assert reply["result"]["session_id"] == params["session_id"]
    assert stored(params) == before


def next_turn(params):
    """The model the next turn admits on: the admit phase's own resolver, no provider."""
    from agent_runtime.config import load_agent_runtime_config
    from agent_runtime.operator_session_inspection import _inspection_persona

    config = load_agent_runtime_config()
    instance = PersonaInstanceStore().get(params["persona_instance_id"])
    with closing(default_persona_session_db()) as db:
        return _resolve_turn_model_selection(session_db=db, session_id=params["session_id"],
            requested_override=None, persona=_inspection_persona(instance, config),
            config=config, instance=instance)


def receipts(caplog, prefix):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix)]


def test_select_then_facts_then_the_next_turn_name_one_model(placed_agent, catalog, caplog):
    caplog.set_level(logging.INFO, logger="agent_runtime.persona_chat_session")
    params = target(placed_agent["persona_instance_id"])

    def agree(chat, name, source):
        facts = inspect("models", chat)["result"]["facts"]
        turn = next_turn(chat)
        assert facts["current_model_id"] == model_key(PROVIDER, name)
        assert model_key(turn["effective_provider"], turn["effective_model"]) == model_key(PROVIDER, name)
        assert receipts(caplog, "chat_turn_model")[-1] == (
            f"chat_turn_model root={chat['session_id']} provider={PROVIDER} model={name} source={source}")

    assert "result" in choose(params, "first")
    agree(params, "first", "override")
    assert "result" in choose(params, "second", "agent_default")
    agree(params, "second", "instance")
    fresh = _call(dict(persona_id=PERSONA, persona_instance_id=params["persona_instance_id"],
        new_session=True, idempotency_key="model-pick-new-chat", client_scope=OWNER))["result"]
    assert fresh["session_id"] != params["session_id"]
    agree({**params, "session_id": fresh["session_id"]}, "second", "instance")
    verb = "model_selection verb=runtime.operator.conversation.model.select"
    assert receipts(caplog, verb) == [
        f"{verb} target={params['session_id']} scope=conversation chosen={model_key(PROVIDER, 'first')} "
        "outcome=applied saved=session_override",
        f"{verb} target={params['session_id']} scope=agent_default chosen={model_key(PROVIDER, 'second')} "
        "outcome=applied saved=persona_instance_store+session_override_cleared",
    ]


def test_a_refused_selection_leaves_a_receipt_and_moves_nothing(placed_agent, catalog, caplog):
    caplog.set_level(logging.INFO, logger="agent_runtime.persona_chat_session")
    params = target(placed_agent["persona_instance_id"])
    before = next_turn(params)
    assert choose(params, "unavailable")["error"]["data"]["reason"] == "model_unavailable"
    assert receipts(caplog, "model_selection")[-1].endswith("outcome=refused:model_unavailable saved=-")
    assert next_turn(params)["effective_model"] == before["effective_model"]


def set_effort(instance_id, **change):
    from types import SimpleNamespace
    from hermes_cli.harness_parts.persona.model_and_skills_commands import _cmd_persona_instance_set_model

    assert _cmd_persona_instance_set_model(SimpleNamespace(
        persona_instance_id=instance_id, json=True, requested_by="operator", **change)) == 0


def next_request_effort(params, model="gpt-5.6-luna"):
    """The effort the next request carries on the wire: the run's reasoning_config as the
    runner resolves it (in the persona's profile), through the codex transport's resolver."""
    from agent.transports.codex import _resolve_reasoning
    from agent_runtime.operator_session_models import _model_profile
    from agent_runtime.profile_runner.models import AgentRunRequest
    from agent_runtime.operator_turn_policy import log_turn_effort, turn_reasoning_config
    from types import SimpleNamespace

    instance = PersonaInstanceStore().get(params["persona_instance_id"])
    request = AgentRunRequest(profile=None, model=model, turn_id="t",
        # as chat_turn_commit.run passes it: the chat's effort, else the instance's
        reasoning_effort=(next_turn(params).get("chat_reasoning_effort")
                          or getattr(instance, "reasoning_effort", None)),
        root_chat_session_id=params["session_id"])
    with _model_profile(instance):
        config = turn_reasoning_config(request, model)
    log_turn_effort(request, SimpleNamespace(model=model, reasoning_config=config), reused=True)
    effort, enabled = _resolve_reasoning(model, {"reasoning_config": config, "is_codex_backend": True})
    return effort if enabled else "none"


def test_effort_select_facts_and_the_next_request_agree(placed_agent, catalog, caplog, capsys):
    from hermes_constants import get_hermes_home

    caplog.set_level(logging.INFO)
    config = get_hermes_home() / "config.yaml"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")),
                                  "agent": {"reasoning_effort": "high"}}), encoding="utf-8")
    params = target(placed_agent["persona_instance_id"])

    def agree(effort, source):
        facts = inspect("models", params)["result"]["facts"]
        assert (facts["reasoning_effort"], facts["reasoning_effort_source"]) == (effort, source)
        assert next_request_effort(params) == effort
        assert receipts(caplog, "chat_turn_effort")[-1].endswith(f"effort={effort} source={source} actor=reused")

    agree("high", "profile")
    set_effort(params["persona_instance_id"], reasoning_effort="low")
    agree("low", "instance")
    assert receipts(caplog, "model_selection verb=persona.instance.set_model")[-1].endswith(
        "scope=agent_instance chosen=provider=-,model=-,effort=low outcome=applied saved=persona_instance_store")
    set_effort(params["persona_instance_id"], use_profile_default=True)
    agree("high", "profile")
    capsys.readouterr()


def test_an_effort_change_moves_the_resident_actor_key():
    from dataclasses import replace
    from agent_runtime.models import PersonaInstance
    from agent_runtime.persona_chat_identity import INSTANCE_IDENTITY_FIELDS, identity_revision

    import inspect as _inspect
    fields = {name: None for name in _inspect.signature(PersonaInstance).parameters}
    base = PersonaInstance(**{**fields, "id": "i", "persona_id": "p"})
    assert identity_revision(base, INSTANCE_IDENTITY_FIELDS) != identity_revision(
        replace(base, reasoning_effort="low"), INSTANCE_IDENTITY_FIELDS)


def test_selected_model_facts_never_walk_inventory(placed_agent, monkeypatch):
    from agent_runtime import operator_session_models as models
    from agent_runtime.serve_rpc.operator_inspection import model_facts
    def forbidden(*args, **kwargs):
        raise AssertionError("facts-only must not load picker inventory")
    monkeypatch.setattr(models, "operator_model_inventory", forbidden)
    reply = model_facts("facts", target(placed_agent["persona_instance_id"]))
    assert "result" in reply
    result = reply["result"]
    assert "models" not in result["facts"]
    assert result["facts"]["reasoning_effort"] == result["model"]["effective_reasoning_effort"]
    assert result["facts"]["reasoning_capabilities"] == result["model"]["reasoning_capabilities"]
    assert result["facts"]["reasoning_capabilities"]["model"] == result["model"]["effective_model"]
    from agent_runtime.serve_rpc.registry import method_tier
    assert method_tier("runtime.operator.conversation.model.facts") == "console"


def effort(params, level):
    return inspect("model.select", {**params, "scope": "conversation", "reasoning_effort": level})


def test_a_chat_effort_runs_this_chat_only_and_survives_a_model_pick(placed_agent, catalog, caplog):
    """One chat quick, another deep, the agent default untouched: the chat tier wins for its own
    chat, a model pick keeps it, and only "use the agent default" resets it."""
    caplog.set_level(logging.INFO)
    params = target(placed_agent["persona_instance_id"])
    opened = _call(dict(persona_id=PERSONA, persona_instance_id=params["persona_instance_id"],
        new_session=True, idempotency_key="effort-other-chat", client_scope=OWNER))["result"]
    other = {**params, "session_id": opened["session_id"]}
    original = PersonaInstanceStore().get(params["persona_instance_id"])

    reply = effort(params, "low")
    assert "result" in reply, reply
    facts = reply["result"]["facts"]
    assert (facts["reasoning_effort"], facts["reasoning_effort_source"]) == ("low", "conversation")
    assert next_turn(params)["chat_reasoning_effort"] == "low"
    assert next_request_effort(params) == "low"
    assert next_turn(other)["reasoning_effort_source"] != "conversation"
    assert next_request_effort(other) != "low"
    assert PersonaInstanceStore().get(original.id) == original
    assert receipts(caplog, "model_selection verb=runtime.operator.conversation.model.select")[-1].endswith(
        "scope=conversation chosen=-,effort=low outcome=applied saved=session_override")

    assert "result" in choose(params, "second")
    assert next_turn(params)["effective_model"] == "second"
    assert next_turn(params)["chat_reasoning_effort"] == "low"
    assert "result" in choose(params, "first", "agent_default")
    assert next_turn(params)["chat_reasoning_effort"] == "low"
    assert next_turn(params)["chat_model"] is None

    assert "result" in effort(params, "")
    assert _chat_model_override_from_config(stored(params)) is None
    assert "result" in effort(params, "high")
    assert "result" in inherit(params)
    assert _chat_model_override_from_config(stored(params)) is None


@pytest.mark.parametrize(("change", "reason"), [
    ({"reasoning_effort": "turbo"}, "invalid_reasoning_effort"),
    ({"reasoning_effort": "low", "model_id": "x"}, "invalid_model_selection"),
    ({"reasoning_effort": "low", "scope": "agent_default"}, "invalid_model_selection"),
    ({"reasoning_effort": 3}, "invalid_model_selection"),
])
def test_a_chat_effort_refusal_moves_nothing(placed_agent, catalog, change, reason):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    reply = inspect("model.select", {**params, "scope": "conversation", **change})
    assert reply["error"]["data"]["reason"] == reason, reply
    assert stored(params) == before


def test_a_chat_effort_cannot_change_unsettled_work(placed_agent, catalog):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    with persona_chat_root_lease(params["session_id"]):
        reply = effort(params, "low")
    assert reply["error"]["data"]["reason"] == "conversation_busy", reply
    assert stored(params) == before


#: auth.json reads per picker open, ratcheted (RT-PICKER-AUTH-REREAD, lane w1021j-chat, 2026-10-21):
#: 327 before the credential-pool snapshot scope, 235 with it (95 load_pool calls collapse to one load
#: per distinct provider). Lane w1022a-upstream (RT-PICKER-AUTH-DIRECT-READS, 2026-10-22): 116-120 once
#: the same scope memoises upstream's read-only probes ``model_switch_providers._auth_store_has_provider``
#: (93) / ``_raw_pool_usable`` (23) to one read per build. The rest are the distinct-provider pool loads
#: (``read_credential_pool`` ~57, ``_seed_from_singletons``) and a handful of others. Never raise it.
PICKER_AUTH_READS_BAR = 120


def test_a_picker_open_reads_auth_json_once_per_provider_pool(placed_agent, catalog, monkeypatch):
    from agent import credential_pool
    from hermes_cli import auth

    params = target(placed_agent["persona_instance_id"])
    assert "result" in inspect("models", params)  # warm the catalog; the count is the steady open
    reads = []
    real = auth._load_auth_store
    counted = lambda *a, **k: reads.append(1) or real(*a, **k)
    monkeypatch.setattr(auth, "_load_auth_store", counted)
    monkeypatch.setattr(credential_pool, "_load_auth_store", counted)  # imported by name there
    assert "result" in inspect("models", params)
    assert 0 < len(reads) <= PICKER_AUTH_READS_BAR, len(reads)


def test_a_local_llama_preset_saved_in_mission_control_is_offered_and_selected(placed_agent, catalog, monkeypatch):
    """RT-LOCAL-LLAMA-PRESET-PICKABLE: the console's local-model entry is a pick, not a refusal.

    Mutation: drop ``_with_local_llama_presets`` from ``_selected_model`` -> the pick answers
    ``model_unavailable``; drop the preset early return -> upstream's switch refuses the
    llamacpp server that is not running yet (``model_unavailable``)."""
    import uuid

    from agent_runtime.providers.local_llama import PROVIDER_ID, provider

    saved, missing = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr("agent_runtime.providers.local_llama_catalog_visibility", lambda: {"models": [
        {"model_id": saved, "display_name": "Qwen", "context_length": 4096, "selectable": True,
         "unavailable_reason": None},
        {"model_id": missing, "display_name": "Gone", "context_length": 4096, "selectable": False,
         "unavailable_reason": "missing_file"}]})
    params = target(placed_agent["persona_instance_id"])
    offered = {row["id"]: row["label"] for row in inspect("models", params)["result"]["facts"]["models"]}
    assert offered[model_key(PROVIDER_ID, saved)] == "Qwen"  # the saved name, never the preset's UUID
    assert model_key(PROVIDER_ID, missing) not in offered
    reply = inspect("model.select", {**params, "model_id": model_key(PROVIDER_ID, saved), "scope": "conversation"})
    assert "result" in reply, reply
    assert reply["result"]["facts"]["current_model_id"] == model_key(PROVIDER_ID, saved)
    override = _chat_model_override_from_config(stored(params))
    assert (override["provider"], override["model"]) == (PROVIDER_ID, saved)
    reply = inspect("model.select", {**params, "model_id": model_key(PROVIDER_ID, saved), "scope": "agent_default"})
    assert "result" in reply, reply
    instance = PersonaInstanceStore().get(params["persona_instance_id"])
    assert (instance.provider, instance.model) == (PROVIDER_ID, saved)
    reply = inspect("model.select", {**params, "model_id": model_key(PROVIDER_ID, missing), "scope": "conversation"})
    assert reply["error"]["data"]["reason"] == "model_unavailable", reply



def test_a_chat_on_another_provider_switches_to_the_model_blocks_own_endpoint(placed_agent, catalog):
    """RT-CHAT-MODEL-SWITCH-TO-A-LISTED-CUSTOM-ENDPOINT: the QA fixture's ``model:`` block endpoint is
    offered as ``custom:custom``; picking it from a chat on another endpoint was refused
    ``model_unavailable`` (upstream knows no ``custom:custom``), and naming it ``custom`` alone ran the
    pick on the FIRST configured endpoint's URL. It applies, reads back, and the next turn runs on it."""
    from hermes_constants import get_hermes_home

    config = get_hermes_home() / "config.yaml"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "model": {
        "provider": "custom", "base_url": "http://127.0.0.1:2/v1", "default": "qa-fixture",
        "api_key": "qa-fixture-nonbillable"}}), encoding="utf-8")
    params = target(placed_agent["persona_instance_id"])
    bare = model_key("custom:custom", "qa-fixture")
    assert bare in [m["id"] for m in inspect("models", params)["result"]["facts"]["models"]]
    assert "result" in choose(params, "first")

    reply = inspect("model.select", {**params, "model_id": bare, "scope": "conversation"})

    assert "result" in reply, reply
    assert inspect("models", params)["result"]["facts"]["current_model_id"] == bare
    turn = next_turn(params)
    assert (turn["effective_provider"], turn["effective_model"]) == ("custom", "qa-fixture")


def test_the_agent_default_names_the_model_blocks_endpoint_as_its_current_model_does(placed_agent, catalog):
    """RT-FU-A-CHATS-AGENT-DEFAULT-NAMES-ITS-CUSTOM-ENDPOINT-THE-WAY-ITS-CURRENT-MODEL-DOES: an agent whose
    default runs on the ``model:`` block's own endpoint (the QA fixture's ``provider: custom`` + ``base_url``)
    had ``current_model_id`` and its choice ``custom:custom`` but ``default_model_id`` the bare ``custom``,
    so a client met one endpoint under two names. Killing mutation: ``operator_model_facts`` building
    ``default_model_id`` from the unmapped ``agent_provider``."""
    from hermes_constants import get_hermes_home

    config = get_hermes_home() / "config.yaml"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "model": {
        "provider": "custom", "base_url": "http://127.0.0.1:2/v1", "default": "qa-fixture",
        "api_key": "qa-fixture-nonbillable"}}), encoding="utf-8")
    params = target(placed_agent["persona_instance_id"])
    bare = model_key("custom:custom", "qa-fixture")

    facts = inspect("models", params)["result"]["facts"]

    assert facts["model_is_default"] is True
    assert facts["current_model_id"] == bare
    assert facts["default_model_id"] == bare
    assert bare in [m["id"] for m in facts["models"]]
