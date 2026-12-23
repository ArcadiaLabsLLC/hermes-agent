from types import SimpleNamespace


def test_codex_readiness_peeks_pool_without_refreshing(monkeypatch):
    from agent import credential_pool
    from agent_runtime.agent_readiness import provider_readiness

    calls = {"peek": 0, "select": 0}

    class Pool:
        def peek(self):
            calls["peek"] += 1
            return SimpleNamespace(runtime_api_key="present")

        def select(self):
            calls["select"] += 1
            raise AssertionError("readiness must not refresh credentials")

    monkeypatch.setattr(credential_pool, "load_pool", lambda provider: Pool())

    assert provider_readiness._compute_provider_issue(
        provider_readiness.resolve_runtime_provider,
        "openai-codex",
        "gpt-5.6",
    ) is None
    assert calls == {"peek": 1, "select": 0}
