"""A profile conversation's permission (``profile:<name>``), as the terminal command sets and previews it."""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.chat_tools import profile_permission_preview, set_chat_permission
from agent_runtime.chat_tools.tool_permissions import ChatToolPermissionStore


def test_a_profile_subjects_mode_is_recorded():
    state = set_chat_permission("profile:default", None, session_id="conversation-1", mode="read_only",
                                reason="operator")["permission_state"]
    assert (state["mode"], state["subject"]) == ("read_only", "profile:default")
    record = ChatToolPermissionStore().get(persona_id="profile:default", session_id="conversation-1")
    assert record is not None and record.mode == "read_only"


def test_an_unknown_profile_is_refused_and_writes_nothing(capsys):
    from hermes_cli.harness_parts.persona.inspect_commands import _cmd_persona_permission_set

    asked = SimpleNamespace(persona_id="profile:no-such-profile", session_id="conversation-1", mode="read_only",
                            reason="operator", expires_at=None, json=True)
    assert _cmd_persona_permission_set(asked) == 2
    assert "profile not found" in capsys.readouterr().out
    assert ChatToolPermissionStore().get(persona_id="profile:no-such-profile", session_id="conversation-1") is None


def test_preview_names_the_requested_modes_blocked_tools_without_writing():
    state = profile_permission_preview("profile:default", session_id="conversation-2",
                                       permission_mode="read_only")["permission_state"]
    assert state["mode"] == "read_only"
    assert {"write_file", "terminal"} <= set(state["blocked_tools"])
    assert "read_file" not in state["blocked_tools"]
    assert ChatToolPermissionStore().get(persona_id="profile:default", session_id="conversation-2") is None
