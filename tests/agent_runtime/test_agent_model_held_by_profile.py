"""An agent's model is held once, by its Hermes profile (owner ruling 2026-12-20).

``runtime.persona.set_model`` writes the persona's profile ``config.yaml`` ``model:`` block through the door the
runtime default uses, with its stale-write clock beside it; the turn's selection reads it back. The model is not
realm-shared: a shared agent's body neither publishes nor adopts one, so it runs on the member's default.
``switch_model`` is faked (it can reach a provider catalog).
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.agents import AgentStore, persona_by_id
from agent_runtime.chat_settings import next_turn_model_selection
from agent_runtime.realm_families.persona_config_pull import apply_persona_config_pull
from agent_runtime.realm_families.persona_config_local import load_raw_config, raw_persona_overrides
from agent_runtime.realm_families.persona_config_projection import project_persona_definitions
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.vocabulary import AgentPersona, yaml_io
from hermes_cli.config import get_config_path
from hermes_cli.model_switch import ModelSwitchResult
from hermes_cli.profiles import create_profile, get_profile_dir


@pytest.fixture(autouse=True)
def accepted_switch(monkeypatch):
    def fake_switch_model(**kwargs):
        return ModelSwitchResult(success=True, new_model=kwargs["raw_input"],
                                 target_provider=kwargs["explicit_provider"] or kwargs["current_provider"],
                                 api_mode="codex_responses", is_global=True)

    monkeypatch.setattr("hermes_cli.model_switch.switch_model", fake_switch_model)


def _root_default(model: str) -> None:
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": {"default": model, "provider": "openai-codex"}}), encoding="utf-8")


def _set_model(**params) -> dict:
    return serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "m", "method": "runtime.persona.set_model", "params": params})


def _next_turn_model(persona_id: str) -> str | None:
    cfg = load_agent_runtime_config()
    selection = next_turn_model_selection(session_db=None, session_id=None, persona=persona_by_id(cfg, persona_id),
                                          config=cfg, instance=None)
    return selection["effective_model"]


def test_a_persona_model_choice_is_held_by_its_profile():
    """Killing mutation: write the pick onto the persona record instead of the profile (or read a stored persona
    tier back in the cascade) -> the profile assertion / the next-turn assertion reddens."""

    _root_default("root-model")
    create_profile("scout")
    AgentStore().save(AgentPersona(id="scout", display_name="Scout", role="agent", hermes_profile="scout"))

    reply = _set_model(persona_id="scout", provider="openai-codex", model="gpt-pick",
                       issued_at="2026-12-20T10:00:00+00:00")
    stale = _set_model(persona_id="scout", provider="openai-codex", model="gpt-older",
                       issued_at="2026-12-20T09:00:00+00:00")

    profile = yaml_io.load((get_profile_dir("scout") / "config.yaml").read_text(encoding="utf-8"))
    assert (reply["result"]["status"], reply["result"]["model"]) == ("applied", "gpt-pick")
    assert profile["model"]["default"] == "gpt-pick"
    assert _next_turn_model("scout") == "gpt-pick"
    assert stale["result"]["status"] == "superseded"
    assert _next_turn_model("scout") == "gpt-pick"


def test_a_shared_agent_runs_on_the_members_default_model(tmp_path):
    """Killing mutation: put ``model`` back in ``PERSONA_DEF_ALLOWED_KEYS`` -> the published body and the
    adopted config entry carry it, and both assertions on them redden."""

    _root_default("member-model")
    declared = {"role": "qa", "display_name": "QA", "model": "teammate-model", "provider": "anthropic",
                "api_mode": "anthropic_messages"}
    published = project_persona_definitions(["qa"], raw_config={"agent_runtime": {"personas": {"qa": declared}}},
                                            records={})
    subtree = tmp_path / "realm"
    (subtree / "store").mkdir(parents=True)
    # An older edition's body still carrying the model keys.
    (subtree / "store" / "personas.yaml").write_text(
        yaml_io.dump({"kind": "realm_persona_config", "schema_version": 1, "personas": {"qa": declared}}),
        encoding="utf-8")

    apply_persona_config_pull("realm_team", subtree)

    assert {"model", "provider", "api_mode"} & set(published.personas["qa"]) == set()
    assert {"model", "provider", "api_mode"} & set(raw_persona_overrides(load_raw_config()).get("qa", {})) == set()
    assert _next_turn_model("qa") == "member-model"
