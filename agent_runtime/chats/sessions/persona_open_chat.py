"""The open of a persona chat, asked by Hermes itself (the first send, a lens follow-up).

It reads its params into ``open_chat.open_persona_chat``'s :class:`~agent_runtime.chats.sessions.open_chat.OpenChatAsk`
and answers that sequence's row. The RPC and CLI verbs that ran it went with the old chat engine; it goes with its
callers (H6 slice 3).
"""

from __future__ import annotations


from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, reason_code

__layer__ = "lanes"

__all__ = [
    "PERSONA_ID_REQUIRED",
]


PERSONA_ID_REQUIRED = "persona_id_required"

#: The reasons of a chat verb's or open's refusal row whose wire code is not ``reason_code(reason)`` (a bad
#: argument ``invalid_*`` -32602, a missing ``*_not_found`` 4001, any other a conflict with stored state 4090):
#: bad arguments the spelling does not say, missing things, and store or service faults.
CHAT_REFUSAL_CODES: dict[str, int] = {
    "content_unavailable": ERR_NOT_FOUND,
    "profile_missing": ERR_NOT_FOUND,
    "unknown_chat_session": ERR_NOT_FOUND,
    "skills_not_loadable": ERR_INVALID_PARAMS,
    "placement_id_not_discriminable": ERR_INVALID_PARAMS,
    PERSONA_ID_REQUIRED: ERR_INVALID_PARAMS,
    "idempotency_key_required": ERR_INVALID_PARAMS,
    "open_chat_refused": ERR_INVALID_PARAMS,
    "authority_unavailable": ERR_HANDLER_FAILED,
    "chat_scope_unresolved": ERR_HANDLER_FAILED,
    "chat_session_db_unavailable": ERR_HANDLER_FAILED,
    "chat_session_persist_failed": ERR_HANDLER_FAILED,
    "chat_verb_payload_missing": ERR_HANDLER_FAILED,
    "clarify_store_unavailable": ERR_HANDLER_FAILED,
    "conversation_owner_unreadable": ERR_HANDLER_FAILED,
    "mission_chat_door_unbound": ERR_HANDLER_FAILED,
    "persona_roster_unavailable": ERR_HANDLER_FAILED,
    "session_db_read_failed": ERR_HANDLER_FAILED,
    "session_db_unavailable": ERR_HANDLER_FAILED,
}


def chat_refusal_code(reason: str) -> int:
    """The wire code of a refusal row's ``error_kind``: its row in :data:`CHAT_REFUSAL_CODES`, else its spelling's."""

    return CHAT_REFUSAL_CODES.get(reason, reason_code(reason))

