"""Real profile stores and the RPC dispatcher; no serve or provider process."""

from tests.agent_runtime.chat_seed import call, fixture
from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.vocabulary import AgentPersona


def test_a_chats_calls_refuse_retargeting_or_missing_sessions_without_mint(tmp_path, monkeypatch):
    """``chats.exact_operator_target``, which every kept call on one chat takes. MUTATION: skip its agent or workspace
    compare, or answer an unknown chat, and its row reddens."""
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    AgentStore().save(AgentPersona(id="builder", display_name="Amelia", role="builder"))
    assert "result" in call("permissions", target)
    for mutation, reason in [
        ({"install_id": "other"}, "installation_changed"),
        ({"workspace_id": "other"}, "workspace_changed"),
        ({"persona_id": "other"}, "agent_changed"),
        ({"session_id": "persona_chat_personainst_other_123456abcdef"}, "session_not_found"),
        ({"session_id": "persona_chat_personainst_builder_abcdef123456"}, "session_not_found"),
        ({"persona_instance_id": "../../outside"}, "conversation_identity_invalid"),
    ]:
        result = call("permissions", {**target, **mutation})
        assert result["error"]["data"]["reason"] == reason, result
    assert PersonaInstanceStore().get(target["persona_instance_id"]).default_chat_session_id == target["session_id"]
