"""Each provider on ``runtime.provider.list`` carries Hermes' readiness word.

Row RT-FU-ETERNIA-READS-EACH-PROVIDERS-READINESS-FROM-THE-PROVIDER-LIST: Eternia stops deriving
connected / spent / refused / no-models itself and reads this word. Read through the serve method.
"""

from __future__ import annotations
import agent_runtime.rpc_methods  # noqa: F401  (the serve process registers every RPC family at start-up)

import pytest

from agent import credential_pool
from agent_runtime.serve_methods import serve_rpc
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


# ── every lane, the active one, its issue and the runtime's access word ─────────────────────────
# Row RT-FU-THE-PROVIDER-LIST-GIVES-EVERY-LANE-ITS-READINESS-ACTIVE-ISSUE-AND-ACCESS: Eternia reads the
# lane set, the active lane, each lane's issue and the access word from the list instead of deriving them.


def _list(monkeypatch, pools: dict, *, logins=(), active: str = "auto") -> dict:
    monkeypatch.setattr(credential_pool, "load_pool", lambda provider: _Pool(*pools.get(provider, ())))
    monkeypatch.setattr(credential_pool, "list_custom_pool_providers", list)
    monkeypatch.setattr(provider_visibility, "provider_visibility_auth_logins", lambda: [
        {"id": pid, "name": pid, "logged_in": logged_in} for pid, logged_in in logins])
    monkeypatch.setattr("hermes_cli.runtime_provider.resolve_requested_provider", lambda requested=None: active)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "p", "method": "runtime.provider.list", "params": {}})
    assert "error" not in reply, reply
    return reply["result"]


def _lanes(result: dict) -> dict[str, dict]:
    return {lane["id"]: lane for lane in result["lanes"]}


def test_a_logged_in_login_only_lane_reads_signed_in(no_sibling_refusals, monkeypatch):
    """Killing mutation: ``login_readiness`` answers ``not_connected`` always -> red."""
    lanes = _lanes(_list(monkeypatch, {}, logins=[("nous", True), ("qwen-oauth", False)]))
    assert (lanes["nous"]["origin"], lanes["nous"]["readiness"]) == ("login", "signed_in_unverified")
    assert lanes["qwen-oauth"]["readiness"] == "not_connected"


def test_each_lane_is_listed_once_and_hidden_ids_never(no_sibling_refusals, monkeypatch):
    result = _list(monkeypatch, {"anthropic": [_entry()], "openai-codex": [_entry()]},
                   logins=[("openai-codex", True), ("claude-code", True)])
    ids = [lane["id"] for lane in result["lanes"]]
    assert len(ids) == len(set(ids))
    assert "claude-code" not in ids and "commandcode-anthropic" not in ids
    lanes = _lanes(result)
    assert lanes["openai-codex"]["origin"] == "credentials"  # the pool row holds the login
    assert {lane["origin"] for lane in result["lanes"]} == {"credentials", "catalog"}
    assert ids[:2] == ["anthropic", "openai-codex"]


def test_the_active_lane_is_marked(no_sibling_refusals, monkeypatch):
    """Killing mutation: ``"active": False`` always -> red."""
    result = _list(monkeypatch, {"openrouter": [_entry()], "anthropic": [_entry()]}, active="openrouter")
    assert result["active_provider_id"] == "openrouter"
    assert [lane["id"] for lane in result["lanes"] if lane["active"]] == ["openrouter"]


def test_a_spent_or_refused_lane_carries_its_issue(no_sibling_refusals, monkeypatch):
    lanes = _lanes(_list(monkeypatch, {
        "openrouter": [_entry(credential_pool.STATUS_EXHAUSTED, 429)],
        "nous": [_entry(credential_pool.STATUS_EXHAUSTED, 401)],
        "anthropic": [_entry()],
    }))
    assert lanes["openrouter"]["issue"]["state"] == "rate_limited"
    assert lanes["nous"]["issue"]["state"] == "auth_failed"
    assert all(isinstance(lanes[pid]["issue"]["message"], str) for pid in ("openrouter", "nous"))
    assert lanes["anthropic"]["issue"] is None


def test_the_runtime_access_word_names_why_no_turn_can_run(no_sibling_refusals, monkeypatch):
    """Killing mutation: drop the usable check in ``provider_access`` -> ``reauthentication_required``, red."""
    refused = {"nous": [_entry(credential_pool.STATUS_EXHAUSTED, 401)]}
    assert _list(monkeypatch, refused)["access"] == "reauthentication_required"
    assert _list(monkeypatch, {**refused, "anthropic": [_entry()]})["access"] == "ready"
    assert _list(monkeypatch, {"openrouter": [_entry(credential_pool.STATUS_EXHAUSTED, 429)]})["access"] \
        == "temporarily_unavailable"
    assert _list(monkeypatch, {})["access"] == "sign_in_required"
