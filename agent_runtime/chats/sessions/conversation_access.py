"""Scoped console access through the native transcript reader."""
from __future__ import annotations

from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, require_peer_owner

__layer__ = "lanes"


def require_peer_chat(session_id: str, peer_install_id: str) -> None:
    """Open the canonical head read-only. All unavailable and foreign roots look alike."""
    from agent_runtime.chats.sessions.persona_chat_history.messages import existing_chat_session

    try:
        with existing_chat_session(session_id=session_id) as session:
            require_peer_owner(session.row, peer_install_id)
    except Exception as exc:
        raise ConversationOwnerError("foreign_session") from exc


def peer_chat_selection(target: str, peer_install_id: str) -> str | None:
    """The newest independent root this peer created on this target, whichever store holds it. Never consult the shared
    pointer."""
    from agent_runtime.chats.sessions.chat_record import open_chat_stores
    from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
    from agent_runtime.upstream_doors import session_db_read_all
    from agent_runtime.vocabulary import PERSONA_INSTANCE_ID_PREFIX

    instance = target if target.startswith(PERSONA_INSTANCE_ID_PREFIX) else None
    found = []
    with open_chat_stores() as stores:
        for _scope, db in stores:
            if db is None:
                raise ConversationOwnerError("conversation_owner_unreadable")
            found += session_db_read_all(db, """
                SELECT id, model_config, started_at FROM sessions
                WHERE hidden=0 AND json_valid(model_config)
                  AND json_extract(model_config, '$.mission_chat_root_id')=id
                  AND json_extract(model_config, '$.peer_install_id')=?
                  AND json_extract(model_config, ?)=?
                  AND (source<>? OR json_extract(model_config, '$.independent_conversation')=1)
                ORDER BY started_at DESC, id DESC LIMIT 1
            """, [peer_install_id, "$.persona_instance_id" if instance else "$.persona_id", target,
                  PERSONA_CHAT_SESSION_SOURCE])
    if not found:
        return None
    row = dict(max(found, key=lambda row: (row["started_at"], row["id"])))
    require_peer_owner(row, peer_install_id)
    return row["id"]
