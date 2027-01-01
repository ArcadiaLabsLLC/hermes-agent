"""What the model picker of a chat is offered, and what one read of it costs."""
from contextlib import closing
import json
import urllib.error

import pytest

from agent_runtime.chat_binding import default_persona_session_db
from agent_runtime.chat_settings import chat_session_model_config
from agent_runtime.chat_settings import model_key
from hermes_cli import models as hermes_models
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.placed_agent import PERSONA, qa_persona, placed_agent, chat_head, OWNER, OTHER  # noqa: F401  (fixtures)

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


def stored(params):
    with closing(default_persona_session_db()) as db:
        return chat_session_model_config(db, params["session_id"])


def test_real_catalog_is_read_without_minting_a_worker(placed_agent):
    params = target(placed_agent["persona_instance_id"])
    before = stored(params)
    reply = inspect("models", params)
    assert "result" in reply, reply
    assert isinstance(reply["result"]["facts"]["models"], list)
    assert reply["result"]["session_id"] == params["session_id"]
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
    for module in (credential_pool.pool, credential_pool.seeding):  # each imports it by name
        monkeypatch.setattr(module, "_load_auth_store", counted)
    assert "result" in inspect("models", params)
    assert 0 < len(reads) <= PICKER_AUTH_READS_BAR, len(reads)


def test_a_local_llama_preset_saved_in_mission_control_is_offered(placed_agent, catalog, monkeypatch):
    """A saved local model is offered under its name; one whose file is gone is not (RT-LOCAL-LLAMA-PRESET-PICKABLE)."""
    import uuid

    from agent_runtime.local_llm import PROVIDER_ID

    saved, missing = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr("agent_runtime.local_llm.local_llama_catalog_visibility", lambda: {"models": [
        {"model_id": saved, "display_name": "Qwen", "context_length": 4096, "selectable": True,
         "unavailable_reason": None},
        {"model_id": missing, "display_name": "Gone", "context_length": 4096, "selectable": False,
         "unavailable_reason": "missing_file"}]})
    params = target(placed_agent["persona_instance_id"])
    offered = {row["id"]: row["label"] for row in inspect("models", params)["result"]["facts"]["models"]}
    assert offered[model_key(PROVIDER_ID, saved)] == "Qwen"  # the saved name, never the preset's UUID
    assert model_key(PROVIDER_ID, missing) not in offered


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
