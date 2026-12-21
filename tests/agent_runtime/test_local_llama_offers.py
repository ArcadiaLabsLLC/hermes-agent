"""Consumer contract for runtime.local_llama.status and config.get, through serve_rpc.handle_request.

The manager, worker and turn lease are real. Only the engine and its endpoint are local fakes.
"""
from copy import deepcopy
import uuid

from agent_runtime.providers.local_llama.config import CONFIG_FIELDS, default_config
from tests.agent_runtime.test_local_llama_adapter import (
    ENDPOINT, SECRET, call, ready,
    dispatched, fixed_admission, manager,  # fixtures
)
from tests.waiting import wait_until

_OPEN = {"offered": True, "reason": None, "detail": None}


def _load_request(preset):
    return {"model_id": preset["model_id"], "preset_revision": preset["revision"],
            "load": preset["load"], "generation": preset["generation"]}


def _terminal():
    def finished():
        operation = call("status")["result"]["operation"]
        return operation if operation["state"] not in ("queued", "running") else None

    return wait_until(finished, what="local llama operation")


def _refused(status, kind, reason, **params):
    row = status
    if "model_id" in params:
        row = next(m for m in status["models"] if m["model_id"] == params["model_id"])
    offer = row["offers"][kind]
    assert offer["reason"] == reason
    reply = call(kind, params)
    assert "error" in reply, reply
    error = reply["error"]
    assert offer == {"offered": False, "reason": error["data"]["reason"], "detail": error["message"]}
    return error


def test_lease_blocks_only_router_offers_and_busy_wins(dispatched, tmp_path, monkeypatch):
    model_id = ready(dispatched, tmp_path)
    dispatched.config["executable_path"] = str(tmp_path / "llama")
    (tmp_path / "llama").touch()
    dispatched.config_store.write(dispatched.config)
    config = call("config.get")["result"]["config"]
    params = _load_request(config["presets"][0])
    assert "result" in call("load", params)
    assert _terminal()["state"] == "succeeded"
    monkeypatch.setattr("hermes_cli.runtime_provider.resolve_runtime_provider",
                        lambda **kw: {"provider": "custom", "api_mode": "chat_completions",
                                      "base_url": ENDPOINT, "api_key": SECRET})
    with dispatched.lease(model_id, "turn-1", "agent-1"):
        status = call("status")["result"]
        assert set(status["offers"]) == {"start", "stop", "config.set"}
        assert set(status["models"][0]["offers"]) == {"load", "unload"}
        for kind, fields in (("start", {}), ("stop", {}), ("load", params), ("unload", {"model_id": model_id})):
            error = _refused(status, kind, "active_turns", **fields)
            assert error["message"] == "A local model turn is active"
            assert error["data"]["active_turns"] == status["active_turns"]
        assert status["offers"]["config.set"] == _OPEN
        # Hold the manager lock through submission. The worker cannot settle before this read.
        with dispatched.lock:
            queued = call("config.set", {"config": config})["result"]
            busy = queued["state"]
            assert busy["active_turns"] and busy["active_operation"]["kind"] == "config.set"
            _refused(busy, "stop", "operation_busy")
            _refused(busy, "config.set", "operation_busy", config=config)
        assert _terminal()["state"] == "succeeded"
    assert call("status")["result"]["offers"]["stop"] == _OPEN


def test_start_and_load_refusals_match_submission_and_status_has_no_effect(dispatched, tmp_path):
    model_id = ready(dispatched, tmp_path)
    dispatched.config["executable_path"] = None
    dispatched.server = "off"
    preset = call("config.get")["result"]["config"]["presets"][0]
    status = call("status")["result"]
    _refused(status, "start", "unconfigured")
    _refused(status, "load", "model_not_ready", **_load_request(preset))
    assert status["models"][0]["offers"]["unload"] == _OPEN
    assert call("status")["result"] == status
    assert not dispatched.engine.loads
    assert str(tmp_path) not in str(status)
    assert "result" in call("unload", {"model_id": model_id})
    assert _terminal()["state"] == "succeeded"
    dispatched.close()
    _refused(call("status")["result"], "start", "manager_unavailable")


def test_saved_load_requires_explicit_replacement_except_for_identical_parameters(dispatched, tmp_path):
    first = ready(dispatched, tmp_path)
    original = dispatched.config["presets"][0]
    other = deepcopy(original)
    other["model_id"] = str(uuid.uuid4())
    dispatched.config["presets"].append(other)
    assert "result" in call("load", _load_request(original))
    assert _terminal()["state"] == "succeeded"
    status = call("status")["result"]
    assert status["models"][0]["offers"]["load"] == _OPEN
    _refused(status, "load", "replacement_required", **_load_request(other))
    original["generation"]["top_k"] += 1
    status = call("status")["result"]
    _refused(status, "load", "replacement_required", **_load_request(original))
    assert "result" in call("load", {"replace_model_id": first, **_load_request(other)})
    assert _terminal()["state"] == "succeeded"
    assert call("status")["result"]["models"][1]["offers"]["load"] == _OPEN


def test_status_walks_the_catalog_once(dispatched, tmp_path):
    ready(dispatched, tmp_path)
    preset = dispatched.config["presets"][0]

    class Catalog(list):
        walks = 0

        def __iter__(self):
            self.walks += 1
            return super().__iter__()

    catalog = Catalog(preset | {"model_id": str(uuid.uuid4())} for _ in range(128))
    dispatched.config["presets"] = catalog
    rows = call("status")["result"]["models"]
    assert len(rows) == len(catalog) and catalog.walks == 1
    assert all(row["offers"] == {"load": _OPEN, "unload": _OPEN} for row in rows)


def test_port_constraint_moves_with_the_validator_in_both_directions(dispatched, monkeypatch):
    dispatched.config.update(default_config())
    before = call("config.get")["result"]
    assert before["constraints"]["port"] == {"type": "integer", "minimum": 1024, "maximum": 65535}
    monkeypatch.setitem(CONFIG_FIELDS["port"], "minimum", 1200)
    monkeypatch.setitem(CONFIG_FIELDS["port"], "maximum", 9000)
    current = call("config.get")["result"]
    assert current["constraints"]["port"] == {"type": "integer", "minimum": 1200, "maximum": 9000}
    assert before["constraints"]["port"]["minimum"] == 1024
    for port, accepted in ((1199, False), (1200, True), (9000, True), (9001, False)):
        config = call("config.get")["result"]["config"] | {"port": port}
        assert "result" in call("config.set", {"config": config})
        operation = _terminal()
        if accepted:
            assert operation["state"] == "succeeded", operation
            assert call("config.get")["result"]["config"]["port"] == port
        else:
            assert operation["state"] == "failed", operation
            assert operation["error"]["reason"] == "invalid_parameter"


def test_saved_choices_and_load_capabilities_share_their_fields(dispatched, tmp_path, monkeypatch):
    ready(dispatched, tmp_path)
    config = dispatched.config
    config["executable_path"] = None
    dispatched.config_store.write(config)
    settings = call("config.get")["result"]
    rules = settings["constraints"]
    assert set(rules) == set(settings["config"])
    fields = rules["presets"]["items"]["fields"]
    preset = settings["config"]["presets"][0]
    assert set(fields) == set(preset)
    for group in ("load", "generation"):
        assert set(fields[group]["fields"]) == set(preset[group])
    generation = fields["generation"]["fields"]
    assert generation["thinking"]["values"] == ["auto", "on", "off"]
    assert generation["max_output_tokens"]["less_than"] == "context_size"
    assert generation["top_p"]["exclusive_minimum"] is True
    assert fields["load"]["fields"]["context_size"]["multiple_of"] == 256
    preset["generation"]["thinking"] = "on"
    assert "result" in call("config.set", {"config": settings["config"]})
    assert _terminal()["state"] == "succeeded"
    preset = call("config.get")["result"]["config"]["presets"][0]
    status = call("status")["result"]
    assert status["capabilities"]["supported_values"]["thinking"] == ["auto"]
    _refused(status, "load", "unsupported_parameter", **_load_request(preset))
    thinking = CONFIG_FIELDS["presets"]["items"]["fields"]["generation"]["fields"]["thinking"]
    monkeypatch.setitem(thinking, "load_values", ["auto", "on"])
    status = call("status")["result"]
    assert status["capabilities"]["supported_values"]["thinking"] == ["auto", "on"]
    assert status["models"][0]["offers"]["load"] == _OPEN
