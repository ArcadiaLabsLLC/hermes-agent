"""``runtime.persona.chat.delete`` — retire one chat root and its bindings.

The sequence is ``chat_delete.delete_chat`` (ownership fence, the root lease, compression-lineage delete, every
dangling binding cleared, the ``persona_chat.deleted`` event), the one ``persona chat delete`` runs; this method
reads its params into a :class:`~agent_runtime.chats.live_log.chat_verbs.chat_delete.DeleteChatAsk` and answers
its row.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["delete_persona_chat"]


def delete_persona_chat(params: dict, *, caller: Any | None = None) -> dict:
    """Params: ``session_id`` (required); ``persona_id``, ``persona_instance_id``,
    ``client_scope``, ``requested_by``. Row: ``session_id``, ``deleted_session``,
    ``cleared_bindings``, ``cleared_binding_count``. An ok row's ``session_id`` is the chat-list row
    removed: the chat is gone from ``runtime.persona.chat.list``, so a client drops that row unread.
    Refusals: ``invalid_client_scope``, ``status: not_found``,
    ``conversation_owner_changed`` (another account's chat; archive's check),
    ``foreign_chat_session``, ``chat_busy``, ``chat_session_db_unavailable``.
    A call that sends no ``client_scope`` keeps its authority, as archive's does."""
    from agent_runtime.chats.live_log.chat_verbs.chat_delete import DeleteChatAsk, delete_chat
    from agent_runtime.chats.live_log.chat_verbs.door import caller_requester
    from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, request_client_scope
    from agent_runtime.chats.sessions.persona_open_chat import _first_text
    from agent_runtime.vocabulary import to_jsonable

    try:
        asker_scope = request_client_scope(params)
    except ConversationOwnerError as exc:
        return {"ok": False, "error_kind": exc.reason, "error": "Invalid conversation owner."}
    code, row, _plain = delete_chat(DeleteChatAsk(
        session_id=_first_text(params, "session_id"),
        persona_id=_first_text(params, "persona_id"),
        persona_instance_id=_first_text(params, "persona_instance_id"),
        client_scope=asker_scope,
        requested_by=caller_requester(params, caller),
    ))
    row = dict(to_jsonable(row))
    if code != 0 and row.get("ok") is True:
        row["ok"] = False
    return row
