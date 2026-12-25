"""Security: a cloud region is a part of the address a request goes to. What is not a region's name builds none, and nobody else
is asked in its place."""

from __future__ import annotations

import json
from types import SimpleNamespace

import openai.resources  # noqa: F401  (loaded once a process, by the first client that is made)
import pytest

from agent.auxiliary_client import _refresh_provider_credentials, call_llm
from agent.auxiliary_unavailable import ProviderNotConfiguredError
from agent.client_lifecycle import ClientLifecycleMixin
from tests.agent_runtime.provider_homes import KEY, homes  # noqa: F401  (a fixture)
from tui_gateway.server import _resolve_agent_model_runtime

SETTING = {"vertex": "vertex.region", "bedrock": "bedrock.region"}
MODEL = {"vertex": "google/gemini-3-flash-preview", "bedrock": "openai.gpt-oss-120b"}
NEXT = "[{provider: deepseek, model: next}]"
NO_REGION = ("elsewhere.test/x", "elsewhere.test:9443", "us-east-1\nx", "us-east-1#", "-us-east-1", "us-east-1-", "US-EAST-1", "us-east-\u0661", "a" * 41)


@pytest.fixture
def cloud(homes, monkeypatch):
    """An agent on a cloud, with another provider's key and that provider next in line, for its turns and its helpers."""
    monkeypatch.setattr("agent.vertex_adapter.get_vertex_credentials", lambda *_: ("a-token", "a-project"))
    monkeypatch.setattr("agent.vertex_adapter.has_vertex_credentials", lambda: True)
    monkeypatch.setattr("agent.bedrock_adapter.has_aws_credentials", lambda *_, **__: True)
    monkeypatch.setattr("hermes_cli.plugins.get_plugin_auxiliary_tasks", list)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(homes.root / "none"))
    homes.sent = []
    monkeypatch.setattr("httpx.Client.send", lambda _self, request, **_: homes.sent.append(request.url.host) or 1 / 0)

    def on(provider, region, main=""):
        homes.save("own", f"model:\n  provider: {main or provider}\n  default: {MODEL[provider]}\nfallback_providers: {NEXT}\n{provider}:\n  region: "
                   f"{json.dumps(region)}\nauxiliary:\n  compression:\n    provider: {provider}\n    model: {MODEL[provider]}\n    fallback_chain: {NEXT}\n",
                   **{KEY: "the-nexts-key", "AWS_BEARER_TOKEN_BEDROCK": "a-token"})
    homes.on = on
    return homes


@pytest.mark.parametrize("provider", SETTING)
def test_what_is_no_region_is_refused(cloud, provider):
    """In a turn, a chat and a helper, by the setting's name and not its value; the next in line does not get it.
    MUTATION: refuse with an ``AuthError``, which the ways to a fallback catch, or answer ``(None, None)`` for a helper: red."""
    cloud.on(provider, region := NO_REGION[0])
    said = cloud.ask()
    assert isinstance(said, str) and SETTING[provider] in said and region not in said
    with pytest.raises(ProviderNotConfiguredError, match=SETTING[provider]):
        cloud.in_a_turn(lambda: _resolve_agent_model_runtime(None, None))  # a chat's own way to its agent, with its own walk
    cloud.on(provider, region, main="deepseek")
    with pytest.raises(ProviderNotConfiguredError, match=SETTING[provider]):
        cloud.in_a_turn(lambda: call_llm("compression", messages=[{"role": "user", "content": "x"}]))
    assert cloud.sent == []


def test_a_region_is_one_plain_name(cloud):
    for provider, region in zip(list(SETTING) * len(NO_REGION), NO_REGION[1:]):
        cloud.on(provider, region)
        assert SETTING[provider] in cloud.ask(), region


@pytest.mark.parametrize("provider, region, host", [
    ("vertex", "global", "aiplatform.googleapis.com/"), ("vertex", "", "aiplatform.googleapis.com/"),
    ("vertex", "northamerica-northeast1", "northamerica-northeast1-aiplatform.googleapis.com/"),
    ("bedrock", "us-gov-west-1", "bedrock-runtime.us-gov-west-1.amazonaws.com"), ("bedrock", "", "bedrock-runtime.us-east-1.amazonaws.com")])
def test_a_region_and_none_go_on(cloud, provider, region, host):
    cloud.on(provider, region)
    assert cloud.ask()[0].startswith(host)


def test_a_region_that_is_changed_under_a_running_chat_is_not_taken_at_its_renewal(cloud):
    """Neither by the chat nor by its helpers, after their token ran out."""
    taken = []
    chat = SimpleNamespace(api_mode="chat_completions", provider="vertex", _adopt_openai_credentials=lambda *to, **_: taken.append(to) or True)

    def renewed():
        return ClientLifecycleMixin._try_refresh_vertex_client_credentials(chat), _refresh_provider_credentials("vertex")
    cloud.on("vertex", "us-central1")
    assert cloud.in_a_turn(renewed) == (True, True) and "//us-central1-aiplatform.googleapis.com/" in taken.pop()[1]
    cloud.on("vertex", NO_REGION[0])
    assert cloud.in_a_turn(renewed) == (False, False) and taken == []
