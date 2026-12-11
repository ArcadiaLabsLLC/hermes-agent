"""Cross-surface contract: the harness runtime default == the top-level
``model.default`` the user sets, unless an explicit ``agent_runtime.*`` override
is present. Guards against the "dropdown says luna, agents run gpt-5.5" split.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.config import load_agent_runtime_config, persona_records_from_config
from agent_runtime.snapshot import build_snapshot


def _point_config_at(monkeypatch, path):
    # load_agent_runtime_config / describe_runtime_default_authority both read
    # get_config_path() from the config module namespace; snapshot.build_snapshot
    # loads the config with no path, so this one patch drives every surface.
    monkeypatch.setattr("agent_runtime.config.loader.get_config_path", lambda: path)


def test_snapshot_runtime_default_follows_top_level_model(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "  provider: openai-codex\n"
        "agent_runtime:\n"
        "  personas:\n"
        "    neko_supervisor:\n"
        "      role: custom-lead\n",
        encoding="utf-8",
    )
    _point_config_at(monkeypatch, p)

    snapshot = build_snapshot()

    assert snapshot["runtime_default"] == {
        "model": "gpt-5.6-luna",
        "provider": "openai-codex",
        "api_mode": "codex_responses",
        "model_source": "model.default",
        "provider_source": "model.provider",
    }
    # The read-only config-show surface agrees.
    assert snapshot["runtime_config"]["default_model"] == "gpt-5.6-luna"
    assert snapshot["runtime_config"]["default_model_source"] == "model.default"


@pytest.mark.parametrize(
    "config_text",
    [
        "model:\n  default: gpt-5.6-luna\n  provider: openai-codex\n",
        "model:\n  default: gpt-5.6-luna\nagent_runtime:\n  default_model: gpt-5.5\n",
        "",
    ],
    ids=["top_level", "runtime_pin", "nothing_set"],
)
def test_default_model_get_answers_the_frames_block(tmp_path, monkeypatch, config_text):
    """``runtime.default_model.get`` carries the snapshot's ``runtime_default`` block key for key, so
    Eternia swaps its read source with no shape change (RT-FU-ETERNIA-READS-THE-RUNTIMES-DEFAULT-MODEL-WITH-ONE-CALL)."""
    from agent_runtime.serve.call_authorization import STDIO_OWNER
    from agent_runtime.serve_rpc import handle_request
    from agent_runtime.serve_rpc.protocol import RpcContext

    p = tmp_path / "config.yaml"
    p.write_text(config_text, encoding="utf-8")
    _point_config_at(monkeypatch, p)

    block = build_snapshot()["runtime_default"]
    request = {"jsonrpc": "2.0", "id": "g1", "method": "runtime.default_model.get", "params": {}}
    result = handle_request(request, RpcContext(caller=STDIO_OWNER))["result"]

    assert {key: result[key] for key in block} == block
    assert set(result) - set(block) == {"contract", "ok", "profile"}


def test_snapshot_runtime_default_reports_explicit_override(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "agent_runtime:\n"
        "  default_model: gpt-5.5\n",
        encoding="utf-8",
    )
    _point_config_at(monkeypatch, p)

    snapshot = build_snapshot()

    assert snapshot["runtime_default"]["model"] == "gpt-5.5"
    assert snapshot["runtime_default"]["model_source"] == "agent_runtime.default_model"
    # And the validation surface warns that the override shadows the user default.
    warnings = snapshot["runtime_config"]["validation"].get("warnings") or []
    assert any(w["field"] == "agent_runtime.default_model" for w in warnings)


def test_unpinned_catalog_persona_resolves_to_top_level_default(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "  provider: openai-codex\n"
        "agent_runtime:\n"
        "  personas:\n"
        "    neko_supervisor:\n"
        "      role: custom-lead\n",
        encoding="utf-8",
    )
    _point_config_at(monkeypatch, p)

    cfg = load_agent_runtime_config()
    neko = next(persona for persona in persona_records_from_config(cfg) if persona.id == "neko_supervisor")

    # The persona-turn cascade bottoms out at cfg.default_model — with no pin it
    # follows the user's top-level default, which is the whole point of the fix.
    assert neko.model == "gpt-5.6-luna"
