"""Each provider on ``runtime.provider.list`` carries Hermes' readiness word.

Row RT-FU-ETERNIA-READS-EACH-PROVIDERS-READINESS-FROM-THE-PROVIDER-LIST: Eternia stops deriving
connected / spent / refused / no-models itself and reads this word. Read through the serve method.
"""

from __future__ import annotations

import pytest

from agent import credential_pool
from agent_runtime.serve import serve_rpc
from agent_runtime.providers import visibility as provider_visibility
from tests.hermes_cli.test_provider_visibility_token_fold_downstream import _namespace, _Pool, _pool_entry


def _entry(status=None, code=None, *, source="manual", token="KEY-0000000000-A"):
    entry = _pool_entry(source=source, token=token)
    entry.last_status, entry.last_error_code = status, code
    entry.last_error_reason = "refused" if status else None
    return entry


def _readiness(monkeypatch, pools: dict, pickers: dict | None = None) -> dict[str, str]:
    monkeypatch.setattr(credential_pool, "load_pool", lambda provider: _Pool(*pools.get(provider, ())))
    monkeypatch.setattr(credential_pool, "list_custom_pool_providers", list)
    if pickers is not None:
        real = provider_visibility._provider_visibility_catalog
        monkeypatch.setattr(provider_visibility, "_provider_visibility_catalog", lambda: [
            {**row, "model_picker": pickers.get(row["id"], row["model_picker"])} for row in real()])
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "p", "method": "runtime.provider.list", "params": {}})
    assert "error" not in reply, reply
    return {row["id"]: row["readiness"] for row in reply["result"]["providers"]}


@pytest.fixture
def no_sibling_refusals(tmp_path, monkeypatch):
    _namespace(tmp_path, monkeypatch, neko_status=None)


def test_each_provider_reads_back_its_readiness(no_sibling_refusals, monkeypatch):
    """Killing mutation: judge every provider ``ready`` -> red."""
    readiness = _readiness(monkeypatch, {
        "anthropic": [_entry()],                                          # healthy, reference catalog
        "openrouter": [_entry(credential_pool.STATUS_EXHAUSTED, 429)],    # a spent key
        "nous": [_entry(credential_pool.STATUS_EXHAUSTED, 401)],          # a refused key
        "openai-codex": [_entry()],                                       # healthy, verified catalog
        "zai": [_entry()],                                                # healthy, catalog unavailable
    }, pickers={"openai-codex": {"catalog_mode": "verified", "model_ids": ["gpt-5"]},
                "zai": {"catalog_mode": "unavailable"}})

    assert readiness == {"anthropic": "signed_in_unverified", "openrouter": "quota_exhausted",
                         "nous": "auth_failed", "openai-codex": "ready", "zai": "no_models"}


def test_an_expired_login_reads_auth_failed(tmp_path, monkeypatch):
    """A static env token a sibling profile's pool found dead is an expired login here."""
    _namespace(tmp_path, monkeypatch, neko_status=credential_pool.STATUS_DEAD, neko_code=401)
    assert _readiness(monkeypatch, {"anthropic": [_pool_entry()]})["anthropic"] == "auth_failed"


def test_the_credential_turns_spend_decides_and_a_verified_empty_catalog_has_no_models(
        no_sibling_refusals, monkeypatch):
    spent_first = [_entry(credential_pool.STATUS_EXHAUSTED, 429), _entry(token="KEY-0000000000-B")]
    readiness = _readiness(monkeypatch, {"openrouter": spent_first, "openai-codex": [_entry()]},
                           pickers={"openai-codex": {"catalog_mode": "verified", "model_ids": []}})
    assert readiness == {"openrouter": "quota_exhausted", "openai-codex": "no_models"}
