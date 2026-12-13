"""The Manual verb through the real authenticated dispatcher and native history owner."""
from pathlib import Path

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_console_suggestions_native import native
from agent_runtime.serve import serve_rpc
from agent_runtime.console import ConsoleSuggestions, single_process_probe
from agent_runtime.console.drafts import settings as suggestion_settings
from agent_runtime.devices.gateway_identity import ensure_install_identity
from agent_runtime.install_roots import paths
from hermes_cli import config
from hermes_cli.harness_parts.serve.suggestion_wiring import suggestion_install_id
from hermes_yaml import safe_load


def test_settings_rpc_projects_the_same_policy_the_writer_enforces(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    install_id = ensure_install_identity(paths.store_root()).install_id
    # Killing mutation: hard-code 10 in the wire or the write validator.
    monkeypatch.setitem(suggestion_settings.NUMERIC_LIMITS, "max_context_messages", (2, 6))
    frames = []
    service = ConsoleSuggestions(tmp_path, probe=single_process_probe(), install_id=suggestion_install_id)
    context = serve_rpc.RpcContext(emit=frames.append, console_suggestions=lambda: service)

    def call(verb, **extra):
        return serve_rpc.handle_request({
            "jsonrpc": "2.0", "id": verb,
            "method": f"runtime.console_suggestions.settings.{verb}",
            "params": {"install_id": install_id, **extra},
        }, context)

    try:
        baseline = call("get")["result"]
        assert baseline["contract"] == 2
        assert baseline["limits"] == {
            "max_context_messages": {"min": 2, "max": 6},
            "cooldown_seconds": {"min": 0, "max": None},
        }
        manifest = Path(__file__).resolve().parents[2] / "plugins/eternia-harness/plugin.yaml"
        schema = safe_load(manifest.read_text(encoding="utf-8"))["config_schema"]
        assert baseline["defaults"] == {
            key: schema[f"console_suggestions_{key}"]["default"]
            for key in ("mode", "max_context_messages", "cooldown_seconds")
        }
        assert all(baseline[key] == value for key, value in baseline["defaults"].items())
        initial = call("subscribe")["result"]
        assert initial["contract"] == 2 and initial["limits"] == baseline["limits"]
        revision = initial["settings_revision"]
        denied = call("set", expected_revision=revision, max_context_messages=7)
        assert denied["error"]["data"]["reason"] == "invalid_context_window"
        changed = call("set", expected_revision=revision, max_context_messages=6)["result"]
        assert changed["contract"] == 2 and changed["max_context_messages"] == 6
        wait_for(lambda: any(f["method"].endswith("settings.changed") for f in frames),
                 5, what="the settings notification arrived")
        notification = next(f["params"] for f in frames if f["method"].endswith("settings.changed"))
        assert notification["subscription_id"] == initial["subscription_id"]
        for key in ("contract", "limits", "defaults", "max_context_messages"):
            assert notification[key] == changed[key]

        def unreadable():
            raise OSError("unreadable fixture")

        monkeypatch.setattr(config, "read_user_config_raw", unreadable)
        unavailable = call("get")["result"]
        assert unavailable["reason"] == "config_unreadable"
        assert unavailable["writable"] is False and unavailable["enabled"] is False
        assert unavailable["contract"] == 2 and unavailable["limits"] == baseline["limits"]
    finally:
        service.close()


def test_manual_rpc_observation_click_and_owner_fences(native):
    home, target = native
    calls = []
    service = ConsoleSuggestions(home, probe=single_process_probe(), install_id=suggestion_install_id, generator=lambda messages: calls.append(messages) or {"text": "Show the next example.", "usage": {}})
    context = serve_rpc.RpcContext(emit=lambda frame: None, console_suggestions=lambda: service)
    prefix = "runtime.operator.conversation.suggestions"
    def call(method, **extra):
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "modes", "method": method, "params": {**target, **extra}}, context)
    try:
        settings = call("runtime.console_suggestions.settings.get")["result"]
        assert settings["mode"] == "off"
        settings = call("runtime.console_suggestions.settings.set", expected_revision=settings["settings_revision"], mode="manual", cooldown_seconds=0)["result"]
        epoch = settings["policy_epoch"]
        assert call(prefix + ".request", expected_policy_epoch=epoch)["error"]["data"]["reason"] == "conversation_not_observed"
        subscribed = call(prefix + ".subscribe")["result"]
        assert subscribed["contract"] == 1 and subscribed["state"] == "idle"
        service.changed()
        assert not calls and service.pool is None
        denied = call(prefix + ".request", expected_policy_epoch=epoch, client_scope="b" * 64)
        assert denied["error"]["data"]["reason"] == "conversation_owner_changed"
        requested = call(prefix + ".request", expected_policy_epoch=epoch)["result"]
        assert requested["contract"] == 1 and requested["accepted"]
        wait_for(lambda: not service.pending and not service.running, 5, what="the suggestion settled")
        assert call(prefix + ".read")["result"]["text"] == "Show the next example."
        assert len(calls) == 1
    finally:
        service.close()
