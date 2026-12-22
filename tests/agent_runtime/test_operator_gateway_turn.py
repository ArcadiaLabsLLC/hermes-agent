"""An agent whose provider transport this build lacks is refused before a token is spent."""

from types import SimpleNamespace

import pytest


def test_an_agent_whose_transport_this_build_lacks_is_refused_before_a_token(monkeypatch):
    # On the owner's phone the bundle had no anthropic transport: every Claude turn died later on
    # ``None.build_kwargs``, retried three times as an unknown failure. Refused here, typed, the console
    # reads ``runtime_dependency_missing``. Positive controls: a shipped transport and a mode no in-tree
    # transport builds both pass.
    from agent import transports

    from agent_runtime.chat_turn import refuse_an_unshipped_transport
    from agent_runtime.providers.dependency_error import ProviderDependencyError

    claude = SimpleNamespace(api_mode="anthropic_messages", provider="anthropic", model="claude-opus-5-5")
    monkeypatch.setattr(transports, "get_transport", lambda mode: None)
    with pytest.raises(ProviderDependencyError) as refused:
        refuse_an_unshipped_transport(claude)
    assert refused.value.reason == "runtime_dependency_missing"
    assert refused.value.provider == "anthropic" and refused.value.model == "claude-opus-5-5"
    assert "anthropic_messages" in refused.value.repair_hint

    refuse_an_unshipped_transport(SimpleNamespace(api_mode="codex_app_server", provider="openai-codex"))
    monkeypatch.setattr(transports, "get_transport", lambda mode: object())
    refuse_an_unshipped_transport(claude)
