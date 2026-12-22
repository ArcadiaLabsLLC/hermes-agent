"""A chat's turns do not resolve an unchanged provider twice, and what was sent is measured against the meter."""

from __future__ import annotations

import time

import pytest

from agent_runtime.chat_turn import AgentRunRequest
from agent_runtime.chat_turn import RUNTIME_RESOLVE_CACHE_TTL_SECONDS
from agent_runtime.chat_turn.engine.operator_turn_runtime import _resolve_request_runtime, _runtime_resolve_cache_key
from tests._downstream._seams import reset_runtime_resolve_cache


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


# ---------------------------------------------------------------------------
# T4 — the alarm rows the frame carries
# ---------------------------------------------------------------------------


def _budget(final_model_input, *, metered):
    from agent_runtime.prompt_observability.context_budget import _context_budget

    return _context_budget(
        {"effective_model": "gpt-5.1", "effective_provider": "openai"},
        final_model_input,
        {"first_call_prompt_tokens": metered, "api_calls": 1},
    )


def _input(*, user_chars, composed_chars=None):
    payload = {
        "messages": [{"role": "user", "content": "u" * user_chars, "bytes": user_chars}],
        "message_count": 1,
    }
    if composed_chars is not None:
        payload["user_message_wire"] = {
            "schema_version": 1,
            "source": "agent_wire",
            "composed_chars": composed_chars,
            "wire_chars": user_chars,
            "bounded": composed_chars != user_chars,
        }
    return payload


def test_a_bounded_turn_raises_a_typed_wire_drift_row_on_the_frame():
    budget = _budget(_input(user_chars=4_000, composed_chars=56_000), metered=1_000)

    drift = budget["wire_drift"]
    assert drift["kind"] == "user_message_bounded_before_wire"
    assert (drift["composed_chars"], drift["wire_chars"]) == (56_000, 4_000)
    assert drift["dropped_chars"] == 52_000


def test_a_healthy_turn_stays_quiet():
    budget = _budget(_input(user_chars=4_000, composed_chars=4_000), metered=1_000)

    assert "wire_drift" not in budget
    assert "estimate_drift_alarm" not in budget


def test_a_record_that_accounts_for_far_less_than_the_meter_alarms():
    budget = _budget(_input(user_chars=4_000), metered=40_000)

    alarm = budget["estimate_drift_alarm"]
    assert alarm["direction"] == "metered_exceeds_record"
    assert alarm["ratio"] == budget["estimate_drift_ratio"] >= alarm["high"]


def test_a_record_that_accounts_for_far_more_than_the_meter_alarms():
    budget = _budget(_input(user_chars=400_000), metered=1_000)

    assert budget["estimate_drift_alarm"]["direction"] == "record_exceeds_metered"


# ---------------------------------------------------------------------------
# T3 — a reused resident actor constructs nothing
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T6 — the runtime resolves once for an unchanged profile
# ---------------------------------------------------------------------------


def _resolved(**overrides):
    """``(runtime, whether it was cached)`` for a turn's request, as every turn resolves it (``OperatorTurn``)."""
    timing: dict = {}
    return _resolve_request_runtime(_request(**overrides), timing), timing["runtime_resolve_cached"]


def test_the_second_send_reuses_the_resolved_runtime(stub_runtime):
    first, second = _resolved(), _resolved()

    assert stub_runtime == [("openai-codex", "gpt-5.6-luna")]
    assert (first[1], second[1]) == (0, 1)
    assert second[0] == first[0] and second[0]["provider"] == "openai-codex"


def test_a_model_switch_re_resolves(stub_runtime):
    _resolved()
    runtime, cached = _resolved(model="gpt-5.6-nova")

    assert len(stub_runtime) == 2
    assert (runtime["model"], cached) == ("gpt-5.6-nova", 0)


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

    assert _resolved()[1] == 0
    assert len(stub_runtime) == 2


def test_resetting_the_memo_forces_a_re_resolve(stub_runtime):
    _resolved()
    reset_runtime_resolve_cache()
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
