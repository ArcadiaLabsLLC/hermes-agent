"""Where a key that a command prints (``key_cmd``) may go: as for a key that is written down, to an address saved with it."""

from __future__ import annotations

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
    """MUTATION: look for the command only in blocks that have an address: red."""
    homes.save("connections", "providers:\n  deepseek:\n    key_cmd: echo a-fetched-key\n")

    def may_go():
        from agent.command_token_source import build_command_token_provider
        from agent_runtime.providers import key_may_go

        key, another = (build_command_token_provider(f"echo {name}") for name in ("a-fetched-key", "the-agents-own"))
        return [key_may_go(address, key) for address in ("https://api.deepseek.com/v1", ELSE)] + [key_may_go(ELSE, another)]

    assert homes.in_a_turn(may_go) == [True, False, True]
