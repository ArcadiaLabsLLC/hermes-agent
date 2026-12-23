"""The suggestion setting: what it stores, and how the serve reads, writes and pushes it. The suggestion itself is the
session owner's (``test_owner_suggestions``)."""

from pathlib import Path

import pytest

from agent_runtime.console import ConsoleSuggestions, SuggestionRefused, SuggestionSettings, suggestion_home
from agent_runtime.console.drafts import settings as suggestion_settings
from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_process.suggestion_wiring import suggestion_install_id
from hermes_cli import config
from hermes_yaml import safe_load
from tests._downstream.load_wait import wait_for


def test_policy_default_off_atomic_cas_and_independent_disable(tmp_path):
    settings = SuggestionSettings(tmp_path)
    first = settings.read()
    assert first["enabled"] is False
    assert not (tmp_path / "state").exists()
    current = settings.write({"expected_revision": first["settings_revision"], "mode": "auto",
        "cooldown_seconds": 100000})
    assert current["enabled"] is True
    with pytest.raises(SuggestionRefused, match="stale_revision"):
        settings.write({"expected_revision": first["settings_revision"], "mode": "off"})
    disabled = settings.write({"expected_revision": current["settings_revision"], "mode": "off"})
    assert disabled["enabled"] is False
    assert disabled["cooldown_seconds"] == current["cooldown_seconds"]


def test_invalid_saved_tuning_still_allows_independent_disable(tmp_path):
    (tmp_path / "config.yaml").write_text("plugins:\n  entries:\n    eternia-harness:\n      settings:\n        console_suggestions_mode: auto\n        console_suggestions_cooldown_seconds: bad\n", encoding="utf-8")
    settings = SuggestionSettings(tmp_path)
    current = settings.read()
    assert current["enabled"] is False and current["cooldown_seconds"] == 3
    assert current["reason"] == "config_invalid" and current["writable"]
    assert settings.write({"expected_revision": current["settings_revision"], "mode": "off"})["enabled"] is False


def test_malformed_config_fail_closed_without_overwrite(tmp_path):
    path = tmp_path / "config.yaml"
    original = "plugins: [broken"
    path.write_text(original, encoding="utf-8")
    settings = SuggestionSettings(tmp_path)
    assert settings.read()["enabled"] is False
    with pytest.raises(Exception):
        settings.write({"expected_revision": "invalid", "mode": "auto"})
    assert path.read_text(encoding="utf-8") == original


def test_manual_mode_persists_as_the_one_stored_fact(tmp_path):
    settings = SuggestionSettings(tmp_path)
    current = settings.write({"expected_revision": settings.read()["settings_revision"], "mode": "manual"})
    assert current["mode"] == "manual" and current["enabled"] is True
    assert SuggestionSettings(tmp_path).read()["mode"] == "manual"
    from hermes_cli.config import read_user_config_raw
    with suggestion_home(tmp_path):
        raw = read_user_config_raw()
    saved = raw["plugins"]["entries"]["eternia-harness"]["settings"]
    assert saved["console_suggestions_mode"] == "manual" and "console_suggestions_enabled" not in saved
    with pytest.raises(SuggestionRefused, match="changes_required"):
        settings.write({"expected_revision": current["settings_revision"], "enabled": True})
    with pytest.raises(SuggestionRefused, match="invalid_mode"):
        settings.write({"expected_revision": current["settings_revision"], "mode": "other"})


@pytest.fixture
def serve_settings(tmp_path, monkeypatch):
    """``(call, frames, install id)``: the serve's settings calls on an empty home, and what it pushed."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    install_id = ensure_install_identity(roots.store_root()).install_id
    frames, service = [], ConsoleSuggestions(tmp_path, install_id=suggestion_install_id)
    context = serve_rpc.RpcContext(emit=frames.append, console_suggestions=lambda: service)
    yield (lambda verb, **extra: serve_rpc.handle_request({
        "jsonrpc": "2.0", "id": verb, "method": f"runtime.console_suggestions.settings.{verb}",
        "params": {"install_id": install_id, **extra}}, context)), frames, install_id
    service.close()


def test_settings_rpc_projects_the_same_policy_the_writer_enforces(serve_settings, monkeypatch):
    call, frames, _install_id = serve_settings
    # Killing mutation: hard-code 10 in the wire or the write validator.
    monkeypatch.setitem(suggestion_settings.NUMERIC_LIMITS, "cooldown_seconds", (0, 600))
    baseline = call("get")["result"]
    assert baseline["contract"] == 2
    assert baseline["limits"] == {
        "cooldown_seconds": {"min": 0, "max": 600},
    }
    manifest = Path(__file__).resolve().parents[2] / "plugins/eternia-harness/plugin.yaml"
    schema = safe_load(manifest.read_text(encoding="utf-8"))["config_schema"]
    assert baseline["defaults"] == {
        key: schema[f"console_suggestions_{key}"]["default"]
        for key in ("mode", "cooldown_seconds")
    }
    assert all(baseline[key] == value for key, value in baseline["defaults"].items())
    initial = call("subscribe")["result"]
    assert initial["contract"] == 2 and initial["limits"] == baseline["limits"]
    revision = initial["settings_revision"]
    denied = call("set", expected_revision=revision, cooldown_seconds=601)
    assert denied["error"]["code"] == -32602
    changed = call("set", expected_revision=revision, cooldown_seconds=600)["result"]
    assert changed["contract"] == 2 and changed["cooldown_seconds"] == 600
    wait_for(lambda: any(f["method"].endswith("settings.changed") for f in frames),
             5, what="the settings notification arrived")
    notification = next(f["params"] for f in frames if f["method"].endswith("settings.changed"))
    assert notification["subscription_id"] == initial["subscription_id"]
    for key in ("contract", "limits", "defaults", "cooldown_seconds"):
        assert notification[key] == changed[key]

    def unreadable():
        raise OSError("unreadable fixture")

    monkeypatch.setattr(config, "read_user_config_raw", unreadable)
    unavailable = call("get")["result"]
    assert unavailable["reason"] == "config_unreadable"
    assert unavailable["writable"] is False and unavailable["enabled"] is False
    assert unavailable["contract"] == 2 and unavailable["limits"] == baseline["limits"]


def test_settings_are_off_at_first_and_change_only_from_their_last_revision(serve_settings):
    """MUTATION: skip the revision check in ``SuggestionSettings.write`` and the stale write goes through."""
    call, _frames, install_id = serve_settings
    result = call("get")
    assert "result" in result, result
    settings = result["result"]
    assert settings["enabled"] is False and settings["install_id"] == install_id
    seen = {"expected_revision": settings["settings_revision"]}
    assert call("set", **seen, cooldown_seconds=-1)["error"]["code"] == -32602
    changed = call("set", **seen, mode="auto")
    assert changed["result"]["enabled"] is True, changed
    assert call("set", **seen, mode="off")["error"]["data"]["reason"] == "stale_revision"
    assert call("get", install_id="other")["error"]["data"]["reason"] == "installation_changed"
