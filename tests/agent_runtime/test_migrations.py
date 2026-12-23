from __future__ import annotations

from agent_runtime.runtime_config import AgentRuntimeConfig
from agent_runtime.runtime_config import effective_config_summary
from agent_runtime.runtime_config.report import validate_runtime_config


def test_validate_runtime_config_warns_on_shadowing_override(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "agent_runtime:\n"
        "  default_model: gpt-5.5\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("agent_runtime.runtime_config.loader.get_config_path", lambda: p)

    result = validate_runtime_config(AgentRuntimeConfig())

    # Warnings never flip ok; they surface the stale-pin divergence.
    assert result["ok"] is True
    assert any(
        w["field"] == "agent_runtime.default_model" and "shadows" in w["reason"]
        for w in result["warnings"]
    )


def test_validate_runtime_config_no_warning_when_authority_is_clean(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("model:\n  default: gpt-5.6-luna\n", encoding="utf-8")
    monkeypatch.setattr("agent_runtime.runtime_config.loader.get_config_path", lambda: p)

    result = validate_runtime_config(AgentRuntimeConfig())

    assert result["ok"] is True
    assert result["warnings"] == []


def test_effective_config_summary_is_redaction_safe(isolate_agent_runtime_root):
    cfg = AgentRuntimeConfig(personas={"dev": {"role": "dev", "api_token": "super-secret-value", "model": "gpt"}})

    summary = effective_config_summary(cfg)

    assert summary["validation"]["ok"] is True
    assert "super-secret-value" not in str(summary)
    assert summary["personas"]["dev"]["api_token"] == "<redacted>"
    # S11 removed bundled role/persona defaults: configured data is authoritative.
    assert summary["effective_personas"]["dev"]["required_mcp_servers"] == []
    # S56 deleted `production_envelope.py` whole: the envelope was hand-written
    # prose keyed on config flags, several of its claims false against this tree.
    # The pin inverts rather than being dropped so a stale producer cannot
    # resurrect a reader. (The three H5/H6-H9/swarm-ceiling cases that had the
    # envelope as their ONLY subject were deleted with it.)
    assert "production_envelope" not in summary
