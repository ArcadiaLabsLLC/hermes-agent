"""A key saved for a provider that also has other names shows as one connection, and goes when it is removed."""

from __future__ import annotations

import pytest

from agent_runtime.rpc_methods import provider as family


@pytest.mark.timeout(20)
@pytest.mark.parametrize("provider, alias", [("gemini-api", "gemini-api-key"), ("upstage", "solar")])
def test_a_saved_key_is_one_row_until_it_is_removed(provider, alias, monkeypatch):
    from hermes_cli.auth import PROVIDER_REGISTRY, resolve_provider
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from hermes_constants import get_hermes_home

    monkeypatch.setattr(family, "_on_phone", lambda: False)
    get_hermes_home().mkdir(parents=True, exist_ok=True)
    assert PROVIDER_REGISTRY[alias].id == provider == resolve_provider(alias)
    key = "made-up-key-for-a-test-0001"

    def rows() -> tuple[list[str], list[str]]:
        """The model menu reads ``providers``, Connections reads ``lanes``."""
        listed = family._runtime_provider_list(1, {})["result"]
        shown = [row["id"] for row in listed["lanes"] if row["origin"] == "credentials"]
        return [row["id"] for row in listed["providers"]], shown

    before = rows()
    assert provider not in before[0]
    saved = family._runtime_provider_key_set(1, {"provider": provider, "key": key})
    assert "error" not in saved, saved
    assert [set(now) - set(then) for now, then in zip(rows(), before)] == [{provider}, {provider}]
    assert resolve_runtime_provider(requested=provider)["api_key"] == key

    listed = family._runtime_provider_list(1, {})["result"]["providers"]
    (credential,) = next(row for row in listed if row["id"] == provider)["credentials"]
    removed = family._runtime_provider_credential_remove(1, {"provider": provider, "credential": credential["id"]})
    assert "error" not in removed, removed
    assert rows() == before
