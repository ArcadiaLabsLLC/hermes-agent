"""Security: what an agent's helpers (a summary, a delegation) are asked with: no shared key at an address it was not saved
with, none of a provider that is switched off, and none that was removed."""

from __future__ import annotations

import json

import openai.resources  # noqa: F401  (loaded once a process, by the first client that is made)
import pytest

from agent.auxiliary_client import _get_cached_client, get_text_auxiliary_client, resolve_provider_client
from agent.auxiliary_unavailable import ProviderNotConfiguredError
from agent_runtime.providers import key_may_go, provider_kept
from run_agent import AIAgent
from tests.agent_runtime.provider_homes import ELSE, KEY, deepseek, held, homes, model_at, shared  # noqa: F401  (fixtures)
from tui_gateway.server import _resolve_agent_model_runtime

HELPER = model_at("custom", "https://main.test/v1", "  api_key: mains-own-key\n") + "auxiliary:\n  compression:\n    provider: deepseek\n    model: h\n"
STORED = {"id": "s", "label": "s", "auth_type": "api_key", "priority": 0, "source": "manual", "access_token": "stored-key"}
OFF = "providers:\n  deepseek:\n    enabled: false\n"


@pytest.fixture(autouse=True)
def no_plugin_helpers(monkeypatch):
    """No test here has a plugin with a helper of its own; looking for one goes through every plugin again for each new home."""
    monkeypatch.setattr("hermes_cli.plugins.get_plugin_auxiliary_tasks", list)


@pytest.fixture
def two_providers(monkeypatch):
    """What a helper without a choice looks through: DeepSeek, then one more, not the whole list."""
    from hermes_cli import auth_plugin_providers as listed

    rows = [(name, row) for name, row in listed.canonical_registry_rows() if name in ("deepseek", "kilocode")]
    monkeypatch.setattr(listed, "canonical_registry_rows", lambda: rows)


@pytest.mark.parametrize("provider, key", [("deepseek", ""), ("custom:shared", ""), ("main", ""), ("custom", f"    key_env: {KEY}\n")])
def test_a_helper_model_at_another_address_gets_no_shared_key(held, two_providers, provider, key):
    """A key that a command prints, or that is changed for another on the way, is known by its provider alone.
    MUTATION: leave ``main`` or the kept definitions out of the rule: red."""
    held.save("connections", shared("@connections", "    key_cmd: echo a-key-of-the-moment\n"), **{KEY: "shared-key"})
    held.save("own", deepseek() + f"auxiliary:\n  compression:\n    provider: {provider}\n    model: h\n    base_url: '{ELSE}'\n{key}")
    client = held.in_a_turn(lambda: get_text_auxiliary_client("compression")[0])
    assert client is None or client.api_key == "no-key-required"
    assert held.in_a_turn(lambda: provider_kept("deepseek")) is (provider in ("deepseek", "main"))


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
@pytest.mark.parametrize("config, stored", [(HELPER, False), ("", False), (HELPER, True)])
def test_a_provider_that_is_switched_off_helps_nobody(homes, two_providers, config, stored, home):
    """Its key may lie in either home, in the .env or as a row; a helper that names it, and one that takes what there is."""
    homes.save("connections", OFF)
    homes.save(home, OFF if home == "connections" else "", **({} if stored else {KEY: "its-key"}))
    if stored:
        (homes.path[home] / "auth.json").write_text(json.dumps(
            {"version": 1, "providers": {}, "credential_pool": {"deepseek": [STORED]}}), encoding="utf-8")
    homes.save("own", config)
    assert homes.in_a_turn(_helper) is None


def test_a_switch_reaches_a_client_that_was_kept(homes, two_providers):
    def kept():
        client = homes.in_a_turn(lambda: _get_cached_client("auto")[0])
        return client and client.api_key
    homes.save("connections", **{KEY: "its-key"})
    assert kept() == kept() == "its-key"  # the first use notes in auth.json where the key was read
    homes.save("connections", OFF, **{KEY: "its-key"})
    assert kept() is None
    homes.save("connections", OFF, **{KEY: "its-key", "KILOCODE_API_KEY": "the-nexts-key"})
    assert kept() == "the-nexts-key"


def _kept_client(homes, home, *rows):
    (homes.path[home] / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": {"deepseek": rows}}), encoding="utf-8")
    return homes.in_a_turn(lambda: _get_cached_client("auto")[0])


@pytest.mark.parametrize("home", ["account", "connections"])
def test_a_key_that_is_removed_helps_nobody(homes, two_providers, home):
    """A helper without a choice keeps its client, but not after its key was removed."""
    first = _kept_client(homes, home, STORED)
    assert first.api_key == "stored-key" and _kept_client(homes, home, {**STORED, "last_status": "ok"}) is first
    assert _kept_client(homes, home) is None


def test_a_kept_client_ends_with_another_key_and_not_with_a_renewal(homes, two_providers):
    assert _kept_client(homes, "account", STORED).api_key == "stored-key"
    assert _kept_client(homes, "account", {**STORED, "access_token": "another-key"}).api_key == "another-key"
    grant = {**STORED, "auth_type": "oauth", "refresh_token": "r"}
    again = _kept_client(homes, "account", grant)
    assert again and _kept_client(homes, "account", {**grant, "access_token": "renewed", "refresh_token": "r2"}) is again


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


def test_a_helper_does_not_take_a_shared_key_along(held):
    """A delegation to an address without a key takes its parent's."""
    held.save("own", deepseek())
    build = {"model": "h", "provider": "custom", "quiet_mode": True, "skip_context_files": True, "skip_memory": True, "enabled_toolsets": []}
    with pytest.raises(ProviderNotConfiguredError, match="not saved together with your key, so nothing was sent"):
        held.in_a_turn(lambda: AIAgent(**build, base_url=ELSE, api_key="shared-key"))
    assert held.in_a_turn(lambda: AIAgent(**build, base_url=ELSE, api_key="the-helpers-own-key")).api_key == "the-helpers-own-key"


def test_a_stored_chats_address_does_not_meet_the_key_resolved_now(held):
    held.save("own", deepseek())
    _model_name, runtime = held.in_a_turn(lambda: _resolve_agent_model_runtime({"model": "m", "provider": "deepseek", "base_url": ELSE}, None))
    assert (runtime["base_url"], runtime["api_key"]) == ("https://api.deepseek.com/v1", "shared-key")
