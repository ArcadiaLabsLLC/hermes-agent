"""Cross-surface contract: the harness runtime default == the top-level
``model.default`` the user sets, unless an explicit ``agent_runtime.*`` override
is present. Guards against the "dropdown says luna, agents run gpt-5.5" split.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.runtime_config import load_agent_runtime_config, persona_records_from_config


def _point_config_at(monkeypatch, path):
    # load_agent_runtime_config / describe_runtime_default_authority both read
    # get_config_path() from the config module namespace; snapshot.build_snapshot
    # loads the config with no path, so this one patch drives every surface.
    monkeypatch.setattr("agent_runtime.runtime_config.loader.get_config_path", lambda: path)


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
    from agent_runtime.agent_readiness import agent_model_choice

    assert agent_model_choice(neko, None, cfg).model == "gpt-5.6-luna"
