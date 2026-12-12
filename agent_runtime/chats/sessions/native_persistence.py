"""Persona-chat live/persisted wire projection at the upstream database flush boundary."""
from agent_runtime.chats.sessions.persona_chat_continuity import (
    native_wire_row,
    record_wire_boundary_drift,
)

__layer__ = "stores"


def project_native_message(agent, msg, content, msg_idx):
    bound = native_wire_row({
        **msg,
        "content": content,
        "tool_calls": msg.get("tool_calls") if isinstance(msg.get("tool_calls"), list) else None,
        "root_chat_session_id": agent._persona_chat_root_session_id,
        "client_message_id": agent._persona_chat_client_message_id,
        "turn_id": agent._persona_chat_turn_id,
    })
    record_wire_boundary_drift(bound)
    msg.clear()
    msg.update(bound.row)
    role = msg.get("role", "unknown")
    platform_id = agent._persona_chat_client_message_id
    if role == "user" and (msg.get("display_kind") == "steer"
                           or (msg.get("display_metadata") or {}).get("steering")):
        platform_id = msg.get("platform_message_id") or f"{platform_id}:input:{msg_idx}"
    if role != "user":
        platform_id = f"{platform_id}:{role}:{msg_idx}"
    msg["platform_message_id"] = platform_id
    return role, msg.get("content")


def project_native_sidecar(row):
    """Sanitize the final DB sidecar, including overrides synthesized upstream."""
    from agent_runtime.chats.sessions.persona_chat_continuity.bounds import redacted_chat_text

    if isinstance(row.get("api_content"), str):
        row["api_content"] = redacted_chat_text(row["api_content"])
        if row["api_content"] == row.get("content"):
            row["api_content"] = None
