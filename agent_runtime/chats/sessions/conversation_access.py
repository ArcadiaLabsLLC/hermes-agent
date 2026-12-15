"""Scoped console access through the native transcript reader."""
from __future__ import annotations

from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, request_client_scope, require_peer_owner
from agent_runtime.chats.sessions.persona_chat_history.messages import existing_persona_chat_messages

__layer__ = "lanes"


def validate_conversation_access(params: dict) -> None:
    owner = request_client_scope(params)
    if owner is None:
        return
    session = params.get("session_id")
    if not isinstance(session, str) or not session:
        # A first send names no chat yet: one that MINTS (``new_session``) has no existing
        # conversation to guard, and the root it mints carries this scope
        # (RT-CHAT-MESSAGE-SCOPE-WITHOUT-SESSION). Without ``new_session`` a session-less send may
        # continue the agent's current chat, which may be another account's, so it stays refused.
        if params.get("new_session") is True:
            return
        raise ConversationOwnerError("conversation_identity_required")
    result = existing_persona_chat_messages(session_id=session,
        check_only=True, client_scope=owner)
    if not result.get("ok"):
        raise ConversationOwnerError(result.get("error_kind") or "conversation_unavailable")


def require_peer_chat(session_id: str, peer_install_id: str) -> None:
    """Open the canonical head read-only. All unavailable and foreign roots look alike."""
    from agent_runtime.chats.sessions.persona_chat_history.messages import existing_chat_session

    try:
        with existing_chat_session(session_id=session_id) as session:
            require_peer_owner(session.row, peer_install_id)
    except Exception as exc:
        raise ConversationOwnerError("foreign_session") from exc


def peer_chat_selection(target: str, peer_install_id: str) -> str | None:
    """The newest independent root this peer created on this target. Never consult the shared pointer."""
    from contextlib import closing
    from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope
    from agent_runtime.chats.sessions.chat_session_db import SessionDbAccess, open_chat_session_db
    from agent_runtime.chats.sessions.persona_chat_continuity import PERSONA_CHAT_SESSION_SOURCE
    from agent_runtime.upstream_doors import session_db_read_all
    from agent_runtime.vocabulary import PERSONA_INSTANCE_ID_PREFIX

    instance = target if target.startswith(PERSONA_INSTANCE_ID_PREFIX) else None
    scope = resolve_conversation_chat_scope(persona_instance_id=instance)
    if scope.db_path is None or not scope.db_path.is_file():
        return None
    db = open_chat_session_db(scope, access=SessionDbAccess.READ)
    if db is None:
        raise ConversationOwnerError("conversation_owner_unreadable")
    with closing(db):
        rows = session_db_read_all(db, """
            SELECT id, model_config FROM sessions
            WHERE source=? AND hidden=0 AND json_valid(model_config)
              AND json_extract(model_config, '$.mission_chat_root_id')=id
              AND json_extract(model_config, '$.peer_install_id')=?
              AND json_extract(model_config, ?)=?
              AND json_extract(model_config, '$.independent_conversation')=1
            ORDER BY started_at DESC, id DESC LIMIT 1
        """, [PERSONA_CHAT_SESSION_SOURCE, peer_install_id,
              "$.persona_instance_id" if instance else "$.persona_id", target])
        if not rows:
            return None
        row = dict(rows[0])
        require_peer_owner(row, peer_install_id)
        return row["id"]
