"""Where a key that a command prints (``key_cmd``) may go: as for a key that is written down, to an address saved with it."""

from __future__ import annotations

import json
from types import SimpleNamespace

import anthropic.resources  # noqa: F401  (loaded once a process, by the first client that is made)
import openai.resources  # noqa: F401  (the same)
import pytest

from agent.auxiliary_client import resolve_provider_client
from agent.auxiliary_unavailable import ProviderNotConfiguredError
from run_agent import AIAgent
from tests.agent_runtime.provider_homes import CHOSEN, ELSE, homes, shared  # noqa: F401  (fixtures)
from tui_gateway.server import _resolve_agent_model_runtime

SAVED = "https://connections.test/v1"
FETCHED = "    key_cmd: echo a-fetched-key\n"


@pytest.fixture(autouse=True)
def nothing_is_sent(monkeypatch):
    monkeypatch.setattr("hermes_cli.plugins.get_plugin_auxiliary_tasks", list)
    monkeypatch.setattr("hermes_cli.plugins.PluginManager.discover_and_load", lambda *_a, **_k: None)  # a second a file, for no part of this
    monkeypatch.setattr("httpx.Client.send", lambda *_a, **_k: 1 / 0)
    monkeypatch.setattr("requests.Session.send", lambda *_a, **_k: 1 / 0)


@pytest.mark.parametrize("home, wire", [("account", "chat_completions"), ("connections", "codex_responses"), ("connections", "anthropic_messages")])
def test_a_key_from_a_command_stays_with_its_address(homes, home, wire):
    """A delegation takes its parent's key along, a stored chat has an address of its own, a helper is asked at another."""
    homes.save(home, shared("@connections", FETCHED + f"    api_mode: {wire}\n"))
    homes.save("own", CHOSEN)

    def chat(address):
        return _resolve_agent_model_runtime({"model": "m", "provider": "custom:shared", "base_url": address}, None)[1]

    def helper(address, awaited):
        return resolve_provider_client("custom:shared", "h", explicit_base_url=address, async_mode=awaited, api_mode=wire)[0]

    def child(address):
        return AIAgent(model="h", provider="custom", base_url=address, api_key=chat(SAVED)["api_key"], api_mode=wire,
                       quiet_mode=True, skip_context_files=True, skip_memory=True, enabled_toolsets=[])

    def asked():
        assert chat(ELSE)["base_url"] == SAVED
        assert chat(SAVED)["api_key"]() == "a-fetched-key"
        assert [helper(ELSE, awaited) for awaited in (False, True)] == [None, None]
        assert None not in [helper(SAVED, awaited) for awaited in (False, True)]
        with pytest.raises(ProviderNotConfiguredError, match="not saved together with your key, so nothing was sent"):
            child(ELSE)
        assert child(SAVED).base_url == SAVED

    homes.in_a_turn(asked)


def test_an_agents_own_command_goes_to_its_own_address(homes):
    """One command, saved in Connections and, with another address, in the agent's own setup."""
    homes.save("connections", shared("@connections", FETCHED))
    homes.save("own", CHOSEN + shared(ELSE, FETCHED))

    def child(address):
        key = _resolve_agent_model_runtime(None, None)[1]["api_key"]
        return AIAgent(model="h", provider="custom", base_url=address, api_key=key, quiet_mode=True, skip_context_files=True, skip_memory=True, enabled_toolsets=[])

    def asked():
        assert [child(address).base_url for address in (ELSE, SAVED)] == [ELSE, SAVED]
        with pytest.raises(ProviderNotConfiguredError):
            child("https://third.test/v1")

    homes.in_a_turn(asked)


def test_a_known_provider_with_a_command_and_no_address_is_asked_at_its_own(homes):
    """The agent's own goes where the agent says, and one whose command was changed during the chat, which nobody has any more,
    nowhere. MUTATION: look for the command only in blocks that have an address: red."""
    homes.save("connections", "providers:\n  deepseek:\n    key_cmd: echo a-fetched-key\n")
    homes.save("own", "providers:\n  mine:\n    base_url: https://mine.test/v1\n    key_cmd: echo the-agents-own\n")

    def may_go():
        from agent.command_token_source import build_command_token_provider
        from agent_runtime.providers import key_may_go

        key, own, changed = (build_command_token_provider(f"echo {name}") for name in ("a-fetched-key", "the-agents-own", "the-one-before"))
        return [key_may_go(address, key) for address in ("https://api.deepseek.com/v1", ELSE)] + [key_may_go(ELSE, own), key_may_go(ELSE, changed)]

    assert homes.in_a_turn(may_go) == [True, False, True, False]


@pytest.mark.parametrize("provider, its_own", [("minimax-oauth", "https://api.minimaxi.com/anthropic"),
                                               ("vertex", "https://europe-west1-aiplatform.googleapis.com/v1beta1/projects/p")])
def test_a_sign_in_that_is_fetched_stays_with_its_provider(homes, monkeypatch, provider, its_own):
    """MiniMax's from Connections, and Google's of whoever is signed in on this computer; an agent's own service account is its own."""
    from agent import vertex_adapter
    from agent_runtime.providers import key_may_go

    signed_in = SimpleNamespace(token="a-google-token", expired=False, expiry=None)
    monkeypatch.setattr(vertex_adapter, "_ensure_google_auth", lambda: True)
    monkeypatch.setattr(vertex_adapter, "_load_credentials", lambda *_: (signed_in, "p"))
    monkeypatch.setattr(vertex_adapter, "_creds_cache", {})
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    homes.save("own", f"model:\n  provider: {provider}\n  default: m\n")
    state = {"access_token": "a-token", "refresh_token": "r", "expires_at": "2099-01-01T00:00:00+00:00", "inference_base_url": "https://api.minimaxi.com/anthropic"}
    (homes.path["connections"] / "auth.json").write_text(json.dumps({"version": 1, "providers": {"minimax-oauth": state}}), encoding="utf-8")

    def agent(**asked):
        runtime = _resolve_agent_model_runtime(None, None)[1]
        return AIAgent(**{"model": "m", **{name: runtime[name] for name in ("provider", "base_url", "api_key", "api_mode")}, **asked},
                       quiet_mode=True, skip_context_files=True, skip_memory=True, enabled_toolsets=[])

    def asked():
        parent = agent()
        with pytest.raises(ProviderNotConfiguredError, match="nothing was sent"):
            agent(provider="custom", base_url=ELSE, api_key=parent.api_key)
        keys = [parent.api_key, *([vertex_adapter.vertex_access_token] if provider == "vertex" else [])]
        host = its_own.split("/")[2]
        for key in keys:
            assert [key_may_go(at, key) for at in (parent.base_url, its_own, f"http://{host}/", f"https://{host}.elsewhere.test/", f"https://elsewhere.test/{host}")] \
                == [True, True, False, False, False]
        return keys

    keys = homes.in_a_turn(asked)
    if provider == "vertex":
        (account := homes.root / "service.json").write_text("{}", encoding="utf-8")
        homes.save("own", "", VERTEX_CREDENTIALS_PATH=str(account))
        vertex_adapter._creds_cache.clear()
        assert homes.in_a_turn(lambda: [key_may_go(ELSE, key) for key in keys]) == [True, True]
