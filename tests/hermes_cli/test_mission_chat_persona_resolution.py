"""An agent's copy id (``personainst_*``) in a persona-id slot names the persona, and an unknown id survives as given."""

from agent_runtime.agents import normalize_persona_or_template_id
from agent_runtime.chat_turn.engine import chat_turn_target


def test_instance_shaped_id_resolves_to_persona(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    assert (
        normalize_persona_or_template_id("personainst_neko_supervisor")
        == "neko_supervisor"
    )


def test_instance_shaped_profile_id_resolves_to_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    assert (
        normalize_persona_or_template_id("personainst_profile_alice")
        == "profile_alice"
    )


def test_unknown_data_declared_id_survives_normalization(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    assert (
        normalize_persona_or_template_id("definitely_not_a_persona_xyz")
        == "definitely_not_a_persona_xyz"
    )


def test_safe_data_declared_persona_precedes_instance_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    resolved = chat_turn_target._resolve_mission_chat_persona_id(
        "Some Display Name", "personainst_dev"
    )
    assert resolved == "Some_Display_Name"
