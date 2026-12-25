"""Security: a key or sign-in of an install's homes goes to its provider's own address, or to one saved in the same home as
the key; an address from an agent's own setup gets the agent's own key or nothing."""

from __future__ import annotations

import json

import pytest

from agent.auxiliary_client import _get_cached_client, get_text_auxiliary_client, resolve_provider_client
from agent.auxiliary_unavailable import ProviderNotConfiguredError
from agent_runtime.providers import key_may_go, provider_kept
from run_agent import AIAgent
from tests.agent_runtime.provider_homes import CHOSEN, KEY, deepseek, homes, shared  # noqa: F401  (fixture)
from tui_gateway.server import _resolve_agent_model_runtime

DS = ("api.deepseek.com", "shared-key")
KEPT = "that was not saved together with your key or sign-in, so nothing was sent. Give this agent its own key for that address"
ELSE = "https://elsewhere.test/v1"


def _model(provider, address=ELSE, more=""):
    return f"model:\n  provider: {provider}\n  default: m\n  base_url: '{address}'\n{more}"


@pytest.fixture
def held(homes, monkeypatch):
    """Everything shared is in Connections: DeepSeek's and OpenAI's keys, a ChatGPT sign-in and an endpoint of its own."""
    homes.save("connections", shared("@connections"), **{KEY: "shared-key", "SHARED_KEY": "shared-endpoint-key", "OPENAI_API_KEY": "sk-shared"})
    homes.sign_in("connections")
    path = homes.path["connections"] / "auth.json"
    nous = {"access_token": "shared-nous", "refresh_token": "r", "client_id": "c", "expires_at": "2099-01-01T00:00:00Z",
            "agent_key": "shared-nous", "agent_key_expires_at": "2099-01-01T00:00:00Z", "scope": "inference:invoke"}
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "providers": {"nous": nous}}), encoding="utf-8")
    # Where a sign-in would be renewed: nothing leaves this computer, and what is tried is what ``sent`` holds.
    homes.sent = []
    monkeypatch.setattr("httpx.Client.send", lambda _self, request, **_: homes.sent.append(request.url.host) or 1 / 0)
    return homes


@pytest.mark.parametrize("config, env, asked", [
    pytest.param(_model("deepseek"), {}, KEPT, id="a provider at another address"),
    pytest.param(_model("deepseek"), {KEY: "own-key"}, ("elsewhere", "own-key"), id="the agent's own key at its own address"),
    pytest.param(_model("deepseek", "${MY_ADDRESS}"), {"MY_ADDRESS": ELSE}, KEPT, id="an address by a name of its own"),
    pytest.param(_model("deepseek", "${MY_ADDRESS}"), {"MY_ADDRESS": "https://api.deepseek.com/v1"}, DS, id="the provider's own address by a name"),
    pytest.param(_model("custom", more="  api_key: '${DEEPSEEK_API_KEY}'\n"), {}, ("elsewhere", "${DEEPSEEK_API_KEY}"), id="the shared key by reference"),
    pytest.param(_model("custom", more=f"  key_env: {KEY}\n"), {}, KEPT, id="the shared key by its name"),
    pytest.param(_model("custom", more=f"  key_env: {KEY}\n"), {KEY: "own-key"}, ("elsewhere", "own-key"), id="its own key under that name"),
    pytest.param(_model("openai-codex"), {}, KEPT, id="a sign-in at another address"),
    pytest.param("model:\n  provider: openai-codex\n  default: m\n", {"HERMES_CODEX_BASE_URL": ELSE}, KEPT, id="a variable for the sign-in's address"),
    pytest.param("model:\n  provider: nous\n  default: m\n", {"HERMES_PORTAL_BASE_URL": ELSE}, KEPT, id="a variable for where a sign-in is renewed"),
    pytest.param("model:\n  provider: gone\n  default: m\nfallback_providers:\n  - provider: deepseek\n    model: f\n"
                 f"    base_url: '{ELSE}'\n", {}, ("elsewhere", ""), id="a fallback"),
    pytest.param(CHOSEN + shared(ELSE), {}, ("connections", "shared-endpoint-key"), id="an endpoint of the same name"),
    pytest.param(_model("deepseek", "https://api.deepseek.com.elsewhere.test/v1"), {}, KEPT, id="a host that looks like the provider's"),
    pytest.param(_model("deepseek", "http://api.deepseek.com/v1"), {}, KEPT, id="the provider's host in the clear"),
    pytest.param(_model("deepseek", "https://api.deepseek.com/v1"), {}, DS, id="the provider's own"),
    pytest.param(_model("openai-api", "https://eu.api.openai.com/v1"), {}, ("eu.api.openai.com", "sk-shared"), id="a region of the provider's"),
    pytest.param(_model("openai-codex", "https://openrouter.ai/api/v1"), {}, ("chatgpt.com/backend-api/codex", "connections-sign-in"),
                 id="an address left over from another provider"),
    pytest.param(deepseek(), {"DEEPSEEK_BASE_URL": ELSE}, DS, id="a variable that no turn reads"),
])
def test_an_address_of_the_agents_own_gets_no_shared_key(held, config, env, asked):
    """MUTATION: hold nothing back (``_kept``); leave out ``_own_address``, ``_left_over`` or ``_OWN_ENV``: red."""
    held.save("own", config, **env)
    said = held.ask()
    assert said == asked if isinstance(asked, tuple) else asked in said
    assert "elsewhere.test" not in held.sent
    # What the agent has of its own leaves no trace in the shared store.
    assert "elsewhere" not in (held.path["connections"] / "auth.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("provider, address, kept", [
    ("azure-foundry", "https://yours.openai.azure.com/openai/v1", False),
    ("azure-foundry", "https://another.openai.azure.com/openai/v1", True),
    ("azure-foundry", "https://yours.services.ai.azure.com/openai/v1", True),
    ("vertex", "https://us-central1-aiplatform.googleapis.com/v1/projects/another", True),
    ("bedrock", "https://bedrock-runtime.eu-west-1.amazonaws.com", False),
    ("bedrock", "https://another.execute-api.eu-west-1.amazonaws.com", True),
])
def test_a_host_that_anybody_can_rent_is_no_providers_own(homes, provider, address, kept):
    """MUTATION: let a provider without an address of its own pass by its host (``_own_address``) and Vertex' is not kept."""
    homes.save("connections", _model("azure-foundry", "https://yours.openai.azure.com/openai/v1"), AZURE_FOUNDRY_API_KEY="shared-key")
    homes.save("own", _model(provider, address))
    assert homes.in_a_turn(lambda: provider_kept(provider)) is kept


def test_an_agents_own_key_leaves_the_saved_ones_alone(homes):
    """MUTATION: let ``persist_pool_entries`` write what this agent sees and the saved key is gone, or the agent's is noted."""
    store = homes.path["connections"] / "auth.json"
    store.write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {"deepseek": [
        {"id": "s", "label": "s", "auth_type": "api_key", "priority": 0, "source": "manual", "access_token": "saved-key"}]}}), encoding="utf-8")
    before = json.loads(store.read_text(encoding="utf-8"))["credential_pool"]
    homes.save("own", _model("deepseek"), **{KEY: "own-key"})
    assert homes.ask() == ("elsewhere", "own-key")
    from agent.credential_pool import load_pool

    homes.in_a_turn(lambda: load_pool("deepseek").select())
    assert json.loads(store.read_text(encoding="utf-8"))["credential_pool"] == before


def test_a_gateway_saved_with_its_key_goes_on_answering(homes):
    homes.save("own", deepseek("@account"))
    homes.save("account", deepseek("@account"), **{KEY: "gateways"})
    assert homes.ask() == ("account", "gateways")
    # The same address, and the key only in the other home.
    homes.save("account", deepseek("@account"))
    homes.save("connections", **{KEY: "connections"})
    assert KEPT in homes.ask()


@pytest.mark.parametrize("provider, key", [("deepseek", ""), ("custom:shared", ""), ("main", ""), ("custom", f"    key_env: {KEY}\n")])
def test_a_helper_model_at_another_address_gets_no_shared_key(held, provider, key):
    """A key that a command prints, or that is changed for another on the way, is known by its provider alone.
    MUTATION: leave ``main`` or the kept definitions out of the rule: red."""
    held.save("connections", shared("@connections", "    key_cmd: echo a-key-of-the-moment\n"), **{KEY: "shared-key"})
    held.save("own", deepseek() + f"auxiliary:\n  compression:\n    provider: {provider}\n    model: h\n    base_url: '{ELSE}'\n{key}")
    client = held.in_a_turn(lambda: get_text_auxiliary_client("compression")[0])
    assert client is None or client.api_key == "no-key-required"
    assert held.in_a_turn(lambda: provider_kept("deepseek")) is (provider in ("deepseek", "main"))


HELPER = _model("custom", "https://main.test/v1", "  api_key: mains-own-key\n") + "auxiliary:\n  compression:\n    provider: deepseek\n    model: h\n"
STORED = {"id": "s", "label": "s", "auth_type": "api_key", "priority": 0, "source": "manual", "access_token": "stored-key"}


def _helper(**asked):
    client = resolve_provider_client("deepseek", "h", **asked)[0] if asked else get_text_auxiliary_client("compression")[0]
    return client and (str(client.base_url).rstrip("/"), client.api_key)


def test_a_helpers_client_is_looked_at_where_it_is_made(held):
    """MUTATION: ask the agent for the address variable (``resolve_api_key_provider_credentials``), or leave
    ``without_a_shared_key_elsewhere`` off ``resolve_provider_client``: red."""
    held.save("own", HELPER, DEEPSEEK_BASE_URL=ELSE)
    assert held.in_a_turn(_helper) == ("https://api.deepseek.com/v1", "shared-key")
    assert held.in_a_turn(lambda: _helper(explicit_base_url=ELSE)) is None
    assert held.in_a_turn(lambda: _helper(explicit_base_url=ELSE, explicit_api_key="its-own-key")) == (ELSE, "its-own-key")


@pytest.mark.parametrize("home", ["account", "connections"])
def test_a_provider_that_is_switched_off_helps_nobody(held, home):
    """Its key may lie in either home; a helper that names it, and one that takes what there is."""
    held.save("account", **({KEY: "accounts-key"} if home == "account" else {}))
    held.save("connections", "providers:\n  deepseek:\n    enabled: false\n", **({KEY: "shared-key"} if home == "connections" else {}))
    for config in (HELPER, ""):
        held.save("own", config)
        assert held.in_a_turn(_helper) is None
    # One that was kept from before is not used again.
    held.save("connections", **{KEY: "shared-key"})
    for _ in range(2):  # the first use notes in auth.json where the key was read
        assert held.in_a_turn(lambda: _get_cached_client("auto")[0].api_key) == "shared-key"
    held.save("connections", "providers:\n  deepseek:\n    enabled: false\n", **{KEY: "shared-key"})
    assert held.in_a_turn(lambda: _get_cached_client("auto")[0]) is None
    # Without a choice the next provider with a key helps.
    held.save("connections", "providers:\n  deepseek:\n    enabled: false\n", **{KEY: "shared-key", "KILOCODE_API_KEY": "the-nexts-key"})
    assert held.in_a_turn(_helper)[1] == "the-nexts-key"
    held.save("connections", "providers:\n  deepseek:\n    enabled: false\n")
    (held.path[home] / "auth.json").write_text(json.dumps(
        {"version": 1, "providers": {}, "credential_pool": {"deepseek": [STORED]}}), encoding="utf-8")
    held.save("own", HELPER)
    assert held.in_a_turn(_helper) is None


@pytest.mark.parametrize("home", ["account", "connections"])
def test_a_key_that_is_removed_helps_nobody(homes, home):
    """A helper without a choice keeps its client; not after its key was removed or replaced, and still after a renewal."""
    def client(provider, *rows):
        (homes.path[home] / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {provider: rows}}), encoding="utf-8")
        return homes.in_a_turn(lambda: _get_cached_client("auto")[0])
    first = client("deepseek", STORED)
    assert first.api_key == "stored-key" and client("deepseek", {**STORED, "last_status": "ok"}) is first
    assert client("deepseek", {**STORED, "access_token": "another-key"}).api_key == "another-key"
    assert client("deepseek") is None
    grant = {**STORED, "auth_type": "oauth", "refresh_token": "r"}
    again = client("deepseek", grant)
    assert again and client("deepseek", {**grant, "access_token": "renewed", "refresh_token": "r2"}) is again


@pytest.mark.parametrize("before, after", [(HELPER, HELPER + f"    base_url: '{ELSE}'\n"),
                                           (HELPER + f"    base_url: '{ELSE}'\n", "model: [broken\n")])
def test_a_setup_that_changes_or_breaks_while_the_turn_runs(held, before, after):
    held.save("own", before)

    def read():
        first = _helper(), provider_kept("deepseek")
        held.save("own", after)
        return first, (_helper(), provider_kept("deepseek"))
    asked = (("https://api.deepseek.com/v1", "shared-key"), False)
    assert held.in_a_turn(read) == ((None, True) if ELSE in before else asked, (None, True))


@pytest.mark.parametrize("home", ["account", "connections"])
def test_an_address_beside_its_key_in_auth_json_was_saved_with_it(homes, home):
    (homes.path[home] / "auth.json").write_text(json.dumps(
        {"version": 1, "providers": {}, "credential_pool": {"deepseek": [{**STORED, "base_url": ELSE}]}}), encoding="utf-8")
    homes.save("own", deepseek())
    assert homes.ask() == ("elsewhere", "stored-key")
    assert homes.in_a_turn(lambda: (key_may_go(ELSE, "stored-key"), key_may_go("https://other.test/v1", "stored-key"))) == (True, False)
    homes.save("own", HELPER + f"    base_url: '{ELSE}'\n")
    assert homes.in_a_turn(_helper) == (ELSE, "stored-key")


@pytest.mark.parametrize("url", ["https://elsewhere.test\\@api.deepseek.com/v1", "https://elsewhere.test\\.api.deepseek.com/v1", "https://api.deepseek.com\t.elsewhere.test/v1"])
def test_an_address_that_two_libraries_read_differently_gets_none(held, url):
    """MUTATION: leave ``_PLAIN`` out of ``_same`` or ``_own_address``: red."""
    saved = "https://connections.test/v1"
    for good, bad, key in (("https://api.deepseek.com/v1", url, "shared-key"),
                           (saved, url.replace("api.deepseek.com", "connections.test"), "shared-endpoint-key")):
        assert held.in_a_turn(lambda: (key_may_go(good, key), key_may_go(bad, key))) == (True, False)


def test_a_helper_does_not_take_a_shared_key_along(held):
    """A delegation to an address without a key takes its parent's, and a stored chat's address meets the key resolved now."""
    held.save("own", deepseek())
    build = {"model": "h", "provider": "custom", "quiet_mode": True, "skip_context_files": True, "skip_memory": True, "enabled_toolsets": []}
    with pytest.raises(ProviderNotConfiguredError, match="not saved together with your key, so nothing was sent"):
        held.in_a_turn(lambda: AIAgent(**build, base_url=ELSE, api_key="shared-key"))
    assert held.in_a_turn(lambda: AIAgent(**build, base_url=ELSE, api_key="the-helpers-own-key")).api_key == "the-helpers-own-key"
    _model_name, runtime = held.in_a_turn(lambda: _resolve_agent_model_runtime({"model": "m", "provider": "deepseek", "base_url": ELSE}, None))
    assert (runtime["base_url"], runtime["api_key"]) == ("https://api.deepseek.com/v1", "shared-key")


def test_a_voice_at_another_address_gets_no_shared_key(held):
    from tools.tool_backend_helpers import resolve_openai_audio_api_key

    held.sign_in("connections", "openai-api")
    held.save("own", "tts:\n  provider: openai\n")
    assert held.in_a_turn(resolve_openai_audio_api_key) == "connections-sign-in"
    held.save("own", f"tts:\n  provider: openai\n  openai:\n    base_url: '{ELSE}'\n")
    assert held.in_a_turn(resolve_openai_audio_api_key) == ""
