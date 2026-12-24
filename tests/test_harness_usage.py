"""Tests for `hermes harness usage` — the typed account-usage envelope.

No live network: sign-in is the providers feature's one fenced fact (``account._signed_in``), a lane's
read is its ``USAGE_LANES`` fetch, and the active provider is resolved by ``usage_lanes.fetch``; each is
monkeypatched so the tests exercise the one usage answer (``usage_envelope``) the command prints.
"""

import argparse
import json
import time
from datetime import datetime, UTC
from types import SimpleNamespace

import pytest

from agent.account_usage import AccountUsageSnapshot, AccountUsageWindow
from hermes_cli.harness_parts import parser as harness_tree
from hermes_cli.harness_parts.usage import commands as usage_commands
from agent_runtime.providers import account as provider_account
from agent_runtime.providers.usage_lanes import fetch as usage_lanes
from agent_runtime.providers.usage_lanes import table as usage_providers


def _snapshot(provider="openai-codex"):
    return AccountUsageSnapshot(
        provider=provider,
        source="usage_api",
        fetched_at=datetime(2026, 7, 23, 12, 34, 56, tzinfo=UTC),
        plan="Pro",
        windows=(
            AccountUsageWindow(
                label="Session",
                used_percent=15.0,
                reset_at=datetime(2026, 7, 23, 15, 0, 0, tzinfo=UTC),
            ),
            AccountUsageWindow(
                label="Weekly",
                used_percent=40.0,
                reset_at=datetime(2026, 7, 27, 0, 0, 0, tzinfo=UTC),
            ),
        ),
        details=("Credits balance: $12.50",),
    )


def _wire_instant(stamp):
    """A wire stamp as an aware instant, after proving it is a UTC ``Z`` stamp."""
    assert isinstance(stamp, str) and stamp.endswith("Z"), stamp
    return datetime.fromisoformat(stamp)


def _wire(monkeypatch, *, signed_in=(), fetches=None, active=None):
    """Sign in to ``signed_in``, answer each lane's read with ``fetches[provider]`` (a zero-arg callable)."""
    monkeypatch.setattr(provider_account, "_signed_in", lambda p: p in signed_in)
    monkeypatch.setattr(usage_lanes, "active_provider_id", lambda: active)
    rows = {p: usage_providers.UsageLane(fetch=fn) for p, fn in (fetches or {}).items()}
    monkeypatch.setattr(usage_lanes, "USAGE_LANES", {**usage_providers.USAGE_LANES, **rows})


def _window_snapshot(provider, *windows):
    return AccountUsageSnapshot(provider=provider, source="usage_api", fetched_at=datetime.now(UTC), windows=windows)


def test_usage_codex_logged_in_active(monkeypatch):
    _wire(monkeypatch, signed_in={"openai-codex"}, fetches={"openai-codex": _snapshot}, active="openai-codex")

    payload = usage_lanes.usage_envelope(timeout=5.0)

    assert payload["schema"] == "hermes.account_usage/v1"
    assert datetime.fromisoformat(payload["generated_at"]).tzinfo is not None
    assert payload["active_provider"] == "openai-codex"
    assert len(payload["lanes"]) == 1

    lane = payload["lanes"][0]
    assert lane["provider"] == "openai-codex"
    assert lane["active"] is True
    assert lane["available"] is True
    assert lane["plan"] == "Pro"
    assert lane["source"] == "usage_api"
    assert lane["display_name"] and "title" in lane
    # The wire stamp is a RELATIONSHIP, not a spelling: UTC, Z-suffixed, the instant the snapshot carried.
    assert _wire_instant(lane["fetched_at"]) == datetime(2026, 7, 23, 12, 34, 56, tzinfo=UTC)
    assert lane["unavailable_reason"] is None

    session, weekly = lane["windows"]
    assert session["label"] == "Session"
    assert session["used_percent"] == 15.0
    assert _wire_instant(session["reset_at"]) == datetime(2026, 7, 23, 15, 0, 0, tzinfo=UTC)
    assert session["detail"] is None
    assert weekly["label"] == "Weekly"
    assert _wire_instant(weekly["reset_at"]) == datetime(2026, 7, 27, 0, 0, 0, tzinfo=UTC)
    assert lane["details"] == ["Credits balance: $12.50"]


def test_usage_lane_fetch_raising_is_isolated(monkeypatch):
    """A raising fetch degrades ONLY its own lane: ``usage_read_failed`` plus the class name in ``failure``,
    never the exception message (which could carry a token / URL)."""

    def raising():
        raise ValueError("Bearer sk-secret-token https://host/path?key=leak")

    _wire(monkeypatch, signed_in={"openai-codex", "anthropic"},
          fetches={"openai-codex": lambda: _window_snapshot("openai-codex", AccountUsageWindow(label="Session", used_percent=5.0)),
                   "anthropic": raising})

    lanes = {lane["provider"]: lane for lane in usage_lanes.usage_envelope(timeout=5.0)["lanes"]}
    assert set(lanes) == {"openai-codex", "anthropic"}
    assert lanes["openai-codex"]["available"] is True
    assert lanes["openai-codex"]["windows"][0]["label"] == "Session"

    failed = lanes["anthropic"]
    assert failed["available"] is False
    assert (failed["unavailable_reason"], failed["failure"]) == ("usage_read_failed", "ValueError")
    assert failed["windows"] == [] and failed["details"] == [] and failed["plan"] is None
    text = json.dumps(failed)
    assert "secret" not in text and "leak" not in text and "https://" not in text


def test_usage_none_snapshot_on_signed_in_lane_is_a_failed_read(monkeypatch):
    _wire(monkeypatch, signed_in={"openrouter"}, fetches={"openrouter": lambda: None})

    (lane,) = usage_lanes.usage_envelope(timeout=5.0)["lanes"]
    assert lane["provider"] == "openrouter"
    assert lane["available"] is False
    assert lane["unavailable_reason"] == "usage_read_failed"
    assert "failure" not in lane


def test_usage_no_logins_emits_empty_lanes(monkeypatch):
    _wire(monkeypatch)

    payload = usage_lanes.usage_envelope(timeout=5.0)
    assert payload["schema"] == "hermes.account_usage/v1"
    assert payload["active_provider"] is None
    assert payload["lanes"] == []


def test_usage_provider_filter_restricts_to_one_lane(monkeypatch):
    # All providers signed in, but the filter narrows to codex only.
    one = lambda: _window_snapshot("openai-codex", AccountUsageWindow(label="Session", used_percent=1.0))
    _wire(monkeypatch, signed_in=set(usage_providers.USAGE_LANES), active="openai-codex",
          fetches={p: one for p in usage_providers.USAGE_LANES})

    payload = usage_lanes.usage_envelope(only_provider="openai-codex", timeout=5.0)
    assert [lane["provider"] for lane in payload["lanes"]] == ["openai-codex"]
    assert payload["lanes"][0]["active"] is True


def test_usage_provider_filter_unknown_provider_yields_empty(monkeypatch):
    _wire(monkeypatch, signed_in=set(usage_providers.USAGE_LANES))

    assert usage_lanes.usage_envelope(only_provider="not-a-provider", timeout=5.0)["lanes"] == []


def test_cmd_usage_json_emits_schema_exit_zero(monkeypatch, capsys):
    _wire(monkeypatch)

    rc = usage_commands._cmd_usage(SimpleNamespace(json=True, provider=None, timeout=5.0))

    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["schema"] == "hermes.account_usage/v1"
    assert data["lanes"] == []


def test_cmd_usage_human_mode_exit_zero(monkeypatch, capsys):
    _wire(monkeypatch, signed_in={"openai-codex"}, fetches={"openai-codex": _snapshot}, active="openai-codex")

    rc = usage_commands._cmd_usage(SimpleNamespace(json=False, provider=None, timeout=5.0))

    assert rc == 0
    out = capsys.readouterr().out
    assert "Active provider: openai-codex" in out
    assert "Session:" in out
    assert "85% remaining (15% used)" in out


def _reject_non_finite_json_token(name):
    raise AssertionError(f"non-finite JSON token in output: {name!r}")


def test_serialize_window_drops_non_finite_percent_and_json_is_strict(monkeypatch):
    """A NaN/inf ``used_percent`` would serialize as the bare ``NaN``/``Infinity`` token — invalid JSON that
    sinks the whole envelope on the Launcher's strict parser. The non-finite window is dropped; the finite
    window survives; the full output is strict JSON."""
    _wire(monkeypatch, signed_in={"openai-codex"}, active="openai-codex", fetches={"openai-codex": lambda: _window_snapshot(
        "openai-codex",
        AccountUsageWindow(label="Session", used_percent=float("nan")),
        AccountUsageWindow(label="Overage", used_percent=float("inf")),
        AccountUsageWindow(label="Weekly", used_percent=42.0))})

    lane = usage_lanes.usage_envelope(timeout=5.0)["lanes"][0]
    assert [w["label"] for w in lane["windows"]] == ["Weekly"]
    assert lane["windows"][0]["used_percent"] == 42.0
    assert lane["available"] is True

    rendered = usage_commands.emit_json(usage_lanes.usage_envelope(timeout=5.0))
    parsed = json.loads(rendered, parse_constant=_reject_non_finite_json_token)
    assert parsed["lanes"][0]["windows"][0]["label"] == "Weekly"


def test_cmd_usage_json_branch_isolates_serialization_failure(monkeypatch, capsys):
    """If emit_json raises inside the --json branch, the verb still prints a minimal valid empty-lanes
    envelope naming the stage and exits 0 (never propagates)."""
    _wire(monkeypatch)

    def boom(_payload):
        raise RuntimeError("Bearer sk-LEAKME could not be serialized")

    monkeypatch.setattr(usage_commands, "emit_json", boom)

    rc = usage_commands._cmd_usage(SimpleNamespace(json=True, provider=None, timeout=5.0))

    assert rc == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["schema"] == "hermes.account_usage/v1"
    assert data["lanes"] == []
    assert data["degraded"] == {"serialize": "RuntimeError"}
    assert "sk-LEAKME" not in out


def test_cmd_usage_build_failure_names_the_stage(monkeypatch, capsys):
    """`_cmd_usage`'s outermost guard: a build that raises still exits 0 with an empty envelope that says the
    build gave way, so empty ``lanes`` is never read as 'no signed-in providers'.

    MUTATION: drop the ``("build", exc)`` argument — red."""

    def boom(**_kwargs):
        raise TimeoutError("build broke")

    monkeypatch.setattr(usage_commands, "usage_envelope", boom)

    rc = usage_commands._cmd_usage(SimpleNamespace(json=True, provider=None, timeout=5.0))
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["lanes"] == [] and data["degraded"] == {"build": "TimeoutError"}

    usage_commands._render_account_usage_human(data)
    out = capsys.readouterr().out
    assert "no signed-in providers detected" not in out
    assert "usage lanes unavailable (TimeoutError)" in out


def test_a_genuinely_empty_scan_still_prints_the_no_providers_claim(monkeypatch, capsys):
    """The honest-empty case: the scan RAN and found none, so the claim prints and no degrade is named.

    MUTATION: gate the claim on something other than ``degraded`` (never print it) — red."""
    _wire(monkeypatch)

    payload = usage_lanes.usage_envelope(timeout=5.0)
    assert payload["lanes"] == [] and "degraded" not in payload

    usage_commands._render_account_usage_human(payload)
    out = capsys.readouterr().out
    assert "no signed-in providers detected" in out
    assert "usage lanes unavailable" not in out


def test_usage_argparse_wires_json_provider_timeout():
    """The real parser build routes `harness usage --json --provider X --timeout N` to _cmd_usage."""
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command")
    harness_tree.build_parser(subs)

    args = parser.parse_args(["harness", "usage", "--json", "--provider", "openai-codex", "--timeout", "5"])
    assert args.func is usage_commands._cmd_usage
    assert args.json is True
    assert args.provider == "openai-codex"
    assert args.timeout == 5.0


def test_usage_lane_slower_than_deadline_times_out_bounded(monkeypatch):
    """A lane fetch that sleeps past the wall-clock deadline degrades to ``usage_read_failed`` with
    ``failure: TimeoutError`` without blocking the fast lane or the overall command."""

    def slow():
        time.sleep(0.5)  # far slower than the 0.15s deadline
        return _window_snapshot("anthropic", AccountUsageWindow(label="Weekly", used_percent=10.0))

    _wire(monkeypatch, signed_in={"openai-codex", "anthropic"},
          fetches={"openai-codex": lambda: _window_snapshot("openai-codex", AccountUsageWindow(label="Session", used_percent=5.0)),
                   "anthropic": slow})

    started = time.monotonic()
    payload = usage_lanes.usage_envelope(timeout=0.15)
    elapsed = time.monotonic() - started

    lanes = {lane["provider"]: lane for lane in payload["lanes"]}
    assert set(lanes) == {"openai-codex", "anthropic"}
    assert lanes["openai-codex"]["available"] is True
    assert lanes["anthropic"]["available"] is False
    assert (lanes["anthropic"]["unavailable_reason"], lanes["anthropic"]["failure"]) == ("usage_read_failed", "TimeoutError")
    assert elapsed < 0.4

    # One named provider has the same bound, and the default one ends inside the 20 s Eternia waits.
    # MUTATION: ``provider_usage`` answering ``usage_answer`` directly -> the late windows, red.
    named = usage_lanes.provider_usage("anthropic", timeout=0.05)
    assert (named["unavailable_reason"], named["failure"]) == ("usage_read_failed", "TimeoutError")
    assert usage_lanes.DEFAULT_USAGE_TIMEOUT <= 17


def _http_status_error(status: int):
    """A real ``httpx.HTTPStatusError`` carrying ``status``, shaped like the one
    ``raise_for_status()`` throws at ``account_usage.py:524``. The message text
    is deliberately token- and URL-shaped so the leak assertions below are not
    vacuous."""
    import httpx

    request = httpx.Request("GET", "https://example.invalid/usage?key=sk-LEAKME")
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError(
        "Bearer sk-LEAKME rejected by https://example.invalid/usage",
        request=request,
        response=response,
    )


@pytest.mark.parametrize("status, failure", [
    (401, "HTTP 401 — re-auth may be required"),
    (500, "HTTP 500"),
])
def test_usage_http_status_is_named_not_swallowed(monkeypatch, status, failure):
    """The operator's live defect: the Codex ``/usage`` endpoint 401s and the console rendered the
    unfalsifiable "no usage data". The lane names the status; only a confirmed auth rejection suggests signing
    in again, and nothing from the exception message (token- and URL-shaped above) crosses.

    MUTATION: have ``usage_failure`` return ``type(exc).__name__`` always, or drop the ``status in (401, 403)``
    guard — red."""

    def rejected():
        raise _http_status_error(status)

    _wire(monkeypatch, signed_in={"openai-codex"}, fetches={"openai-codex": rejected}, active="openai-codex")

    (lane,) = usage_lanes.usage_envelope(timeout=5.0)["lanes"]
    assert (lane["available"], lane["unavailable_reason"], lane["failure"]) == (False, "usage_read_failed", failure)
    text = json.dumps(lane)
    assert "sk-LEAKME" not in text and "https://" not in text and "example.invalid" not in text


def test_every_usage_window_carries_its_scope():
    """RT-USAGE-WINDOW-SCOPE-SERIALIZE: ``scope`` reaches the wire, so the launcher can tell an
    Opus-only week from the account cap. KILLING MUTATION: drop ``"scope": window.scope`` from
    ``_serialize_usage_window`` -> KeyError, red."""
    from agent_runtime.providers.usage_lanes.serialize import _serialize_usage_window

    account = _serialize_usage_window(AccountUsageWindow(label="Current week", used_percent=10.0))
    opus = _serialize_usage_window(AccountUsageWindow(label="Opus week", used_percent=95.0, scope="model"))
    assert account["scope"] == "account"
    assert opus["scope"] == "model"
    # The Anthropic reader marks exactly its model-family weeks as model-scoped.
    from agent.account_usage import _usage_windows

    windows = _usage_windows(
        {"seven_day": {"utilization": 0.1}, "seven_day_opus": {"utilization": 0.9}},
        (("seven_day", "Current week"), ("seven_day_opus", "Opus week")), "utilization", "resets_at",
        fraction=True, model_scoped={"seven_day_opus"},
    )
    assert [_serialize_usage_window(w)["scope"] for w in windows] == ["account", "model"]

