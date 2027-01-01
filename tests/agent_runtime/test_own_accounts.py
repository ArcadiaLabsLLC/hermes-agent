"""An agent with a key, sign-in or endpoint of its own pays with that one, before the one in Connections; when it does not work,
the agent says so and nobody else's is spent."""

from __future__ import annotations

import json

import pytest

from agent.error_surface import build_error_surface_from_result
from agent_runtime.providers import answering_account, own_sign_ins, pays_itself, provider_kept
from hermes_cli.fork_install import hold_to_shipped_plugins
from tests.agent_runtime.provider_homes import CHOSEN, KEY, deepseek, held, homes, shared

hold_to_shipped_plugins()  # as every Hermes process begins
CODEX = "model:\n  provider: openai-codex\n  default: gpt-5-codex\n"
CLAUDE = "model:\n  provider: anthropic\n  default: m\n"
FALLBACK = "fallback_providers:\n  - provider: openai-api\n    model: spare\n"
LATER = 4_102_444_800_000


def _claude_file(homes, where):
    (homes.path[where] / ".anthropic_oauth.json").write_text(json.dumps(
        {"accessToken": f"sk-ant-oat01-{where}", "refreshToken": where, "expiresAt": LATER}), encoding="utf-8")


def _store(homes, where):
    return json.loads((homes.path[where] / "auth.json").read_text(encoding="utf-8"))


def _dead_sign_in(homes):
    homes.sign_in("own")
    store = _store(homes, "own")
    store["credential_pool"]["openai-codex"][0].update(last_status="dead", last_error_code=401)
    (homes.path["own"] / "auth.json").write_text(json.dumps(store), encoding="utf-8")


def test_an_agents_own_account_comes_first(held):
    """Each kind, with Connections having the same kind. What the shared store holds stays as it is."""
    before = _store(held, "connections")
    held.save("own", deepseek(), **{KEY: "own-key"})
    assert held.ask() == ("api.deepseek.com", "own-key")
    held.save("own", CODEX)
    held.sign_in("own")
    assert held.ask()[1] == "own-sign-in"
    _claude_file(held, "connections")
    _claude_file(held, "own")
    held.save("own", CLAUDE)
    assert held.ask()[1] == "sk-ant-oat01-own"
    held.save("own", CHOSEN + shared("@own"), SHARED_KEY="own-endpoint-key")
    assert held.ask() == ("own", "own-endpoint-key")
    held.save("own", (CHOSEN + shared("@own", "    api_key: written-there\n")).replace("shared", "mine"))
    assert held.ask() == ("own", "written-there")
    assert {**_store(held, "connections")["credential_pool"], "anthropic": []} == {**before["credential_pool"], "anthropic": []}


def test_the_shared_model_is_asked_on_the_agents_own_key(homes):
    homes.save("connections", deepseek(), **{KEY: "connections"})
    homes.save("own", **{KEY: "own-key"})
    assert homes.ask() == ("api.deepseek.com", "own-key")
    # A gateway of the person's, saved with its key: that is one whole, and the agent chose no model of its own.
    homes.save("connections", deepseek("@connections"), **{KEY: "connections"})
    assert homes.ask() == ("connections", "connections")


def test_a_copy_of_a_shared_account_is_not_the_agents_own(held):
    """So what is renewed, replaced or removed in Connections holds for the agent too."""
    held.save("own", deepseek(), **{KEY: "shared-key"})
    assert not held.in_a_turn(lambda: provider_kept("deepseek"))
    (held.path["own"] / "auth.json").write_text(json.dumps(_store(held, "connections")), encoding="utf-8")
    assert not held.in_a_turn(lambda: pays_itself("openai-codex") or pays_itself("nous"))
    for copied in (shared("@own"), shared("@own", "")):
        held.save("own", CHOSEN + copied)
        assert held.ask() == ("connections", "shared-endpoint-key")


def test_another_agent_goes_on_with_the_shared_one(held):
    held.save("own", deepseek(), **{KEY: "own-key"})
    other = held.root / "profiles/mimi"
    other.mkdir()
    assert held.in_a_turn(lambda: (provider_kept("deepseek"), provider_kept("deepseek", other))) == (True, False)


def test_an_agents_own_key_goes_to_no_shared_endpoint(homes):
    homes.save("connections", shared("@connections", f"    key_env: {KEY}\n"), **{KEY: "connections"})
    homes.save("own", CHOSEN, **{KEY: "own-key"})
    assert homes.ask() == ("connections", "connections")


def test_an_own_account_that_fails_spends_nobody_elses(held):
    """Neither the same provider's in Connections, nor the model that Connections falls back on; one that the agent chose
    itself is asked."""
    config = held.path["connections"] / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + FALLBACK, encoding="utf-8")
    held.save("own", CODEX)
    _dead_sign_in(held)
    assert "account of its own, and that one did not work. The one in Connections was not used." in held.ask()
    # Refused by the provider once it was sent, it reads alike, and no button leads to Connections.
    refused = {"failed": True, "failure_reason": "auth", "error": "401"}
    said = held.in_a_turn(lambda: build_error_surface_from_result(refused, provider="openai-codex", model="m"))
    assert said["message"] == held.ask() and "auth_kind" not in said
    assert "message" not in held.in_a_turn(lambda: build_error_surface_from_result(refused, provider="deepseek", model="m"))
    held.save("own", CODEX + FALLBACK)
    assert held.ask() == ("api.openai.com", "sk-shared")


def test_a_refused_key_of_an_own_endpoint_leads_to_no_other(held):
    """The turn knows a named endpoint as ``custom`` only."""
    refused = {"failed": True, "failure_reason": "auth", "error": "401"}

    def said():
        return held.in_a_turn(lambda: build_error_surface_from_result(refused, provider="custom", model="m"))

    held.save("own", (CHOSEN + shared("@own", "    api_key: written-there\n")).replace("shared", "mine"))
    assert "an endpoint of its own, and that one did not work" in said()["message"]
    held.save("own", CHOSEN)  # the shared one: Connections is where it is mended
    assert "message" not in said()


def test_a_chats_own_choice_of_model_spends_nobody_elses_either(held):
    """The model picked in a chat is paid by the agent while its usual one is not: the shared list is not walked for it."""
    from hermes_cli.auth import AuthError
    from hermes_cli.runtime_provider import load_config, resolve_runtime_with_fallback

    config = held.path["connections"] / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + deepseek() + FALLBACK, encoding="utf-8")
    _dead_sign_in(held)

    def ask():
        return resolve_runtime_with_fallback(load_config(), requested="openai-codex")[0]["api_key"]

    # MUTATION: leave ``spares_the_shared`` out of the walk and this is answered with the shared key.
    with pytest.raises(AuthError):
        held.in_a_turn(ask)
    held.save("own", FALLBACK)
    assert held.in_a_turn(ask) == "sk-shared"


def test_an_agents_page_says_whose_account_answers(held):
    def said(provider="deepseek"):
        return held.in_a_turn(lambda: answering_account(provider))

    assert (said(), said("anthropic")) == ("connections", None)
    held.save("own", **{KEY: "own-key"})
    assert said() == "own"
    held.save("own", CHOSEN + shared("@own"), SHARED_KEY="own-endpoint-key")
    assert (said("custom:shared"), said()) == ("own", "connections")
    held.save("account", GROQ_API_KEY="older", ANTHROPIC_API_KEY="older")
    assert said("anthropic") == "account_folder"


def test_what_is_switched_off_in_connections_is_off_for_an_agent_with_its_own(homes):
    homes.save("connections", "providers:\n  deepseek:\n    enabled: false\n")
    homes.save("own", deepseek(), **{KEY: "own-key"})
    assert homes.ask().startswith("DeepSeek is switched off")


@pytest.mark.parametrize("provider", ["openai-codex", "anthropic"])
def test_an_own_sign_in_is_renewed_in_the_agents_own_store(homes, monkeypatch, provider):
    """Its renewal token is good for one time: kept anywhere else, the agent is signed out at the next."""
    from agent.credential_pool import load_pool

    def row(name, ends):
        return {"id": name, "label": name, "auth_type": "oauth", "priority": 0, "source": "manual:device_code",
                "access_token": f"{name}-old", "refresh_token": name, "expires_at_ms": ends, "expires_at": "2020-01-01T00:00:00Z"}

    for where in ("connections", "own"):
        (homes.path[where] / "auth.json").write_text(json.dumps(
            {"version": 1, "providers": {}, "credential_pool": {provider: [row(where, 1_700_000_000_000)]}}), encoding="utf-8")
    renewed = {"access_token": "renewed", "refresh_token": "next", "expires_at_ms": LATER, "last_refresh": "2026-12-26T00:00:00Z"}
    monkeypatch.setattr("hermes_cli.auth.refresh_codex_oauth_pure", lambda *_a, **_k: dict(renewed))
    monkeypatch.setattr("agent.anthropic_credentials.refresh_anthropic_oauth_pure", lambda *_a, **_k: dict(renewed))
    before = _store(homes, "connections")
    homes.save("own", CODEX if provider == "openai-codex" else CLAUDE)

    def renew():
        assert own_sign_ins(provider) == homes.path["own"].resolve() / "auth.json"
        pool = load_pool(provider)
        return pool.try_refresh_current() if pool.select() else pool.entries()

    homes.in_a_turn(renew)
    [saved] = _store(homes, "own")["credential_pool"][provider]
    assert (saved["access_token"], saved["refresh_token"]) == ("renewed", "next")
    assert _store(homes, "connections") == before


def test_the_detail_of_an_agent_names_the_account(held):
    from types import SimpleNamespace

    from agent_runtime.agent_views.detail import _with_its_settings
    from agent_runtime.install_roots import resolve_persona_profile

    persona = SimpleNamespace(id="neko", hermes_profile="neko")
    held.save("own", **{KEY: "own-key"})
    assert resolve_persona_profile(persona).readiness == "ready"
    assert [_with_its_settings(persona, {"effective_provider": provider})["provider_account"]
            for provider in ("deepseek", "openai-codex", None)] == ["own", "connections", None]


def test_a_turn_whose_own_account_fails_midway_spends_nobody_elses(held, monkeypatch):
    """MUTATION: leave the fallback row out of ``around_upstream.HELD`` and the shared model is tried."""
    from unittest.mock import MagicMock

    from agent import route_binding
    from agent.chat_completion_helpers import try_activate_fallback

    config = held.path["connections"] / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + FALLBACK, encoding="utf-8")
    _dead_sign_in(held)
    tried = []
    monkeypatch.setattr(route_binding, "bind_route_entry", lambda _agent, entry, *_: tried.append(entry["model"]))

    def fails():
        agent = MagicMock(provider="openai-codex", model="gpt-5-codex", _fallback_index=0, _unavailable_fallback_keys=set(),
                          _fallback_chain=[{"provider": "openai-api", "model": "spare"}], _credential_pool=None, _rate_limited_until=0)
        return try_activate_fallback(agent)

    held.save("own", CODEX)
    assert not held.in_a_turn(fails) and tried == []
    held.save("own", CODEX + FALLBACK)  # a list of the agent's own is its choice
    assert not held.in_a_turn(fails) and tried == ["spare"]
