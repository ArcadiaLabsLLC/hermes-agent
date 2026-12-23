"""A chat's remembered provider answer is dropped when the model, provider, config, profile home or sign-in changes."""

from __future__ import annotations

import time

import pytest

from agent_runtime.chat_turn import AgentRunRequest
from agent_runtime.chat_turn import RUNTIME_RESOLVE_CACHE_TTL_SECONDS
from agent_runtime.chat_turn.engine.operator_turn_runtime import _resolve_request_runtime, _runtime_resolve_cache_key


@pytest.fixture
def stub_runtime(monkeypatch):
    calls: list[tuple[str, str]] = []

    def _resolve(requested, target_model):
        calls.append((requested, target_model))
        return {
            "provider": requested,
            "model": target_model,
            "api_mode": "codex_responses",
        }

    monkeypatch.setattr(
        "agent_runtime.chat_turn.engine.operator_turn_runtime.resolve_runtime_provider", _resolve
    )
    return calls


def _request(**overrides) -> AgentRunRequest:
    fields = dict(profile=None, provider="openai-codex", model="gpt-5.6-luna", session_id="session_1",
                  user_message="hi", root_chat_session_id="chat_root_1")
    fields.update(overrides)
    return AgentRunRequest(**fields)


def _resolved(**overrides):
    """A turn's runtime, as every turn resolves it (``OperatorTurn``)."""
    return _resolve_request_runtime(_request(**overrides))


def test_a_model_switch_re_resolves(stub_runtime):
    _resolved()
    runtime = _resolved(model="gpt-5.6-nova")

    assert len(stub_runtime) == 2
    assert runtime["model"] == "gpt-5.6-nova"


def test_a_provider_switch_re_resolves(stub_runtime):
    _resolved()
    _resolved(provider="anthropic")

    assert len(stub_runtime) == 2


def test_editing_config_yaml_invalidates_the_memo(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    config = tmp_path / "config.yaml"
    config.write_text("model:\n  default: a\n", encoding="utf-8")
    request = _request()

    before = _runtime_resolve_cache_key(request)
    time.sleep(0.01)
    config.write_text("model:\n  default: bb\n", encoding="utf-8")

    assert _runtime_resolve_cache_key(request) != before


def test_the_memo_is_scoped_to_the_profile_home(tmp_path, monkeypatch):
    request = _request()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "alice"))
    alice = _runtime_resolve_cache_key(request)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "bob"))

    assert _runtime_resolve_cache_key(request) != alice


def test_the_memo_ttl_stays_under_the_token_refresh_skew():
    """The safety bound, pinned structurally — behaviour cannot demonstrate it.

    A memo handed out T seconds after resolution carries a token with at least
    ``skew - T`` seconds of validity. Raise the TTL past the skew and the runner
    starts handing turns expired OAuth credentials; no unit test would notice,
    because the credential is opaque here. So pin the rule.
    """

    from hermes_cli.auth import ACCESS_TOKEN_REFRESH_SKEW_SECONDS

    assert RUNTIME_RESOLVE_CACHE_TTL_SECONDS > 0
    assert RUNTIME_RESOLVE_CACHE_TTL_SECONDS < ACCESS_TOKEN_REFRESH_SKEW_SECONDS / 2


def test_an_expired_memo_re_resolves(stub_runtime, monkeypatch):
    _resolved()
    assert len(stub_runtime) == 1

    clock = time.monotonic() + RUNTIME_RESOLVE_CACHE_TTL_SECONDS + 1
    monkeypatch.setattr("agent_runtime.chat_turn.engine.operator_turn_runtime.time.monotonic", lambda: clock)

    _resolved()
    assert len(stub_runtime) == 2


def test_native_auth_owners_invalidate_rotation_and_signout(tmp_path, monkeypatch):
    from hermes_cli import auth
    profile = tmp_path / "profile" / "auth.json"
    shared = tmp_path / "shared" / "auth.json"
    profile.parent.mkdir(); shared.parent.mkdir()
    monkeypatch.setattr(auth, "_auth_file_path", lambda: profile)
    monkeypatch.setattr(auth, "_global_auth_file_path", lambda: shared)
    request = _request()
    previous = _runtime_resolve_cache_key(request)
    for path in (profile, shared):
        path.write_text("first", encoding="utf-8")
        current = _runtime_resolve_cache_key(request)
        assert current != previous
        previous = current
        replacement = path.with_suffix(".new")
        replacement.write_text("rotated credential", encoding="utf-8")
        replacement.replace(path)
        current = _runtime_resolve_cache_key(request)
        assert current != previous
        previous = current
        path.unlink()
        current = _runtime_resolve_cache_key(request)
        assert current != previous
        previous = current
