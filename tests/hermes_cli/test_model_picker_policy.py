"""Account-scoped picker contract and safe failure states."""
import base64
import json
from pathlib import Path

from hermes_cli import auth, auth_codex, provider_catalog
from agent_runtime.providers import picker_policy as model_picker_policy
from agent_runtime.providers import login_catalog as provider_login_catalog
from agent_runtime.providers.picker_policy import model_picker_policy_for


def _token(account: str) -> str:
    claims = {"https://api.openai.com/auth": {"chatgpt_account_id": account}}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"header.{encoded}.signature"


def test_descriptor_projection_matches_shared_wire_fixture(monkeypatch):
    fixture = json.loads((Path(__file__).parents[1] / "fixtures/model_picker_policy_v1.json").read_text())
    codex = fixture["policies"]["openai-codex"]
    models = {mid: codex["context_windows"].get(mid) for mid in codex["model_ids"]}
    token = _token("account-a")
    monkeypatch.setattr(auth_codex, "_read_codex_tokens", lambda: {"tokens": {"access_token": token}})
    monkeypatch.setattr(model_picker_policy, "get_verified_codex_models", lambda value: dict(models))
    monkeypatch.setattr(provider_catalog, "provider_catalog", list)
    rows = {row["id"]: row for row in provider_login_catalog.provider_login_catalog()}
    for slug, policy in fixture["policies"].items():
        assert rows[slug]["model_picker"] == policy
    assert token not in json.dumps(rows)


def test_unverified_and_empty_catalog_are_distinct(monkeypatch):
    monkeypatch.setattr(auth_codex, "_read_codex_tokens", lambda: {"tokens": {"access_token": _token("a")}})
    monkeypatch.setattr(model_picker_policy, "get_verified_codex_models", lambda value: None)
    unavailable = model_picker_policy_for("openai-codex")
    assert unavailable["catalog_mode"] == "unavailable"
    assert "model_ids" not in unavailable
    monkeypatch.setattr(model_picker_policy, "get_verified_codex_models", lambda value: {})
    empty = model_picker_policy_for("openai-codex")
    assert empty["catalog_mode"] == "verified"
    assert empty["model_ids"] == []


def test_failure_isolation_and_secret_redaction(monkeypatch):
    def fail(**kwargs):
        raise RuntimeError("secret-token-and-account-id")
    monkeypatch.setattr(auth_codex, "_read_codex_tokens", fail)
    monkeypatch.setattr(auth_codex, "_pool_codex_credential", lambda: ("", ""))
    monkeypatch.setattr(provider_catalog, "provider_catalog", list)
    rows = {row["id"]: row for row in provider_login_catalog.provider_login_catalog()}
    assert rows["openai-codex"]["model_picker"]["catalog_mode"] == "unavailable"
    assert "secret-token" not in json.dumps(rows)
    assert rows["anthropic"]["model_picker"]["catalog_mode"] == "reference"


def test_verified_cache_is_account_scoped_and_expires(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    calls = []
    def fetch(token):
        calls.append(token)
        return {"gpt-6-astra": 272_000} if token == _token("a") else {"gpt-5.6-sol": None}
    monkeypatch.setattr(model_picker_policy, "_fetch_verified_models_from_api", fetch)
    a, b = _token("a"), _token("b")
    assert model_picker_policy.get_verified_codex_models(a) == {"gpt-6-astra": 272_000}
    assert model_picker_policy.get_verified_codex_models(a) == {"gpt-6-astra": 272_000}
    assert model_picker_policy.get_verified_codex_models(b) == {"gpt-5.6-sol": None}
    assert calls == [a, b]
    cache = json.loads(model_picker_policy._picker_cache_path().read_text())
    assert a not in json.dumps(cache) and b not in json.dumps(cache)
    cache["expires"] = 0
    model_picker_policy._picker_cache_path().write_text(json.dumps(cache))
    assert model_picker_policy.get_verified_codex_models(b) == {"gpt-5.6-sol": None}
    assert calls == [a, b, b]


def test_live_result_never_synthesizes_spark_or_astra(monkeypatch):
    token = _token("account-a")
    class Response:
        status_code = 200
        def json(self):
            return {"models": [{"slug": "gpt-5.6-terra", "visibility": "show"}]}
    import httpx
    sent = []
    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: sent.append((url, kwargs["headers"])) or Response())
    assert model_picker_policy._fetch_verified_models_from_api(token) == {
        "gpt-5.6-terra": None, "gpt-5.6-terra-900k": 900_000}
    # Upstream's reader asks as the newest client, with upstream's account header.
    url, headers = sent[0]
    assert url.endswith("client_version=99.0.0")
    assert headers["ChatGPT-Account-ID"] == "account-a"


def test_picker_cache_follows_the_profile_home_override(tmp_path, monkeypatch):
    """The cache lives under ``get_hermes_home()``, so a profile override moves it."""

    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    ambient = tmp_path / "ambient"
    profile = tmp_path / "profiles" / "alice"
    monkeypatch.setenv("HERMES_HOME", str(ambient))
    # Positive control: with no override the ambient home answers.
    assert model_picker_policy._picker_cache_path().parent.parent == ambient
    token = set_hermes_home_override(profile)
    try:
        assert model_picker_policy._picker_cache_path() == (
            profile / "cache" / "codex-model-picker.json"
        )
    finally:
        reset_hermes_home_override(token)


def _expiring_token(account: str, exp: float) -> str:
    claims = {"https://api.openai.com/auth": {"chatgpt_account_id": account}, "exp": exp}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"header.{encoded}.signature"


def test_unavailable_carries_a_typed_reason(monkeypatch):
    """An ``unavailable`` answer says WHY: an expiring token is transient (probe again after the
    runtime refreshes), a missing one is not, a live one whose catalog failed is a third case."""
    import time

    monkeypatch.setattr(model_picker_policy, "get_verified_codex_models", lambda value: None)
    monkeypatch.setattr(auth_codex, "_read_codex_tokens",
                        lambda: {"tokens": {"access_token": _expiring_token("a", time.time() + 30)}})
    assert model_picker_policy_for("openai-codex")["error"] == "credential_expiring"
    monkeypatch.setattr(auth_codex, "_read_codex_tokens",
                        lambda: {"tokens": {"access_token": _expiring_token("a", time.time() + 3600)}})
    assert model_picker_policy_for("openai-codex")["error"] == "catalog_unverified"
    monkeypatch.setattr(auth_codex, "_read_codex_tokens", dict)
    monkeypatch.setattr(auth_codex, "_pool_codex_credential", lambda: ("", ""))
    policy = model_picker_policy_for("openai-codex")
    assert (policy["catalog_mode"], policy["error"]) == ("unavailable", "credential_missing")
    monkeypatch.setattr(model_picker_policy, "get_verified_codex_models", lambda value: {"m": None})
    monkeypatch.setattr(auth_codex, "_read_codex_tokens",
                        lambda: {"tokens": {"access_token": _expiring_token("a", time.time() + 3600)}})
    assert "error" not in model_picker_policy_for("openai-codex")


def test_each_model_carries_the_context_size_the_account_gives_it(tmp_path, monkeypatch):
    """Standard is not one size: each id answers its own, the ``-900k`` pick what its catalog allows,
    from the live answer and from the cache alike; a model whose size is unknown is left out."""
    import httpx

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(auth_codex, "_read_codex_tokens", lambda: {"tokens": {"access_token": _token("a")}})
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"models": [
                {"slug": "fixture-small", "visibility": "show", "context_window": 272_000, "max_context_window": 872_000},
                {"slug": "fixture-large", "visibility": "show", "context_window": 500_000, "max_context_window": 500_000},
                {"slug": "fixture-unsized", "visibility": "show"},
            ]}

    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: calls.append(url) or Response())
    for _ in range(2):
        policy = model_picker_policy_for("openai-codex")
        assert set(policy["model_ids"]) == {"fixture-small", "fixture-small-900k", "fixture-large", "fixture-unsized"}
        assert policy["context_windows"] == {
            "fixture-small": 272_000, "fixture-small-900k": 872_000, "fixture-large": 500_000}
    assert len(calls) == 1
