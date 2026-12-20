"""A chat turn's and a chat open's refusals on the wire: the turn or the open names its kind, the serve
picks the JSON-RPC code.

Below every verb family that answers one (``chat``, ``channel``, the conversation create), so none of them
reaches into another for the mapping.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.serve.rpc.serve_rpc.protocol import err

__layer__ = "lanes"


def chat_turn_refused(rid: Any, refusal: Any) -> dict:
    """A chat turn's refusal on the wire: the turn names its kind, the serve picks the error code."""

    from agent_runtime.chat_turn import REFUSED_CONFLICT, REFUSED_INVALID, REFUSED_UNAVAILABLE
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS

    code = {REFUSED_INVALID: ERR_INVALID_PARAMS, REFUSED_CONFLICT: ERR_CONFLICT,
            REFUSED_UNAVAILABLE: ERR_HANDLER_FAILED}[refusal.kind]
    return err(rid, code, refusal.message, refusal.data)


def open_chat_refusal_codes() -> dict[str, int]:
    """Open-chat refusal ``error_kind`` -> JSON-RPC code: the serve's half of the refusal.

    ``perform_persona_instance_open_chat`` names WHAT went wrong (its refusal's
    ``error_kind``) and owns no transport code; the lanes that answer it on the
    wire (``runtime.persona.instance.open_chat``,
    ``runtime.agent.conversation.create``, the channel conversation open) pick
    the number here. A kind not in the table (the untyped
    ``{"ok": False, "error": …}`` refusals) falls to ``ERR_INVALID_PARAMS``: an
    untyped refusal from the open is always the request being wrong rather than
    the runtime failing.

    A MAP rather than a branch, for the reason the method registry is a dict: a
    test can iterate it, and a kind the open learns to emit later is a row.
    """

    from agent_runtime.chat_turn import ChatErrorKind
    from agent_runtime.chats import (
        INSTALLATION_CHANGED,
        INVALID_CONVERSATION_OWNER,
        KILL_ACTIVE_RETIRED,
        PERSONA_ID_REQUIRED,
    )
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND

    codes = {
        # -- the request was not sayable ------------------------------------
        ChatErrorKind.INVALID_REQUEST: ERR_INVALID_PARAMS,
        KILL_ACTIVE_RETIRED: ERR_INVALID_PARAMS,
        INVALID_CONVERSATION_OWNER: ERR_INVALID_PARAMS,
        PERSONA_ID_REQUIRED: ERR_INVALID_PARAMS,
        # ``PersonaChatMintError`` codes: the new-session arm's replay key.
        # They are the mint's own strings, not ``ChatErrorKind`` members, and
        # they reach the row through ``_emit_persona_open_chat_error``'s
        # ``error_kind=exc.code``.
        "idempotency_key_required": ERR_INVALID_PARAMS,
        "idempotency_key_invalid": ERR_INVALID_PARAMS,
        "invalid_client_scope": ERR_INVALID_PARAMS,
        "invalid_subject": ERR_INVALID_PARAMS,
        "persona_not_found": ERR_NOT_FOUND,
        "profile_missing": ERR_NOT_FOUND,
        "scope_denied": ERR_CONFLICT,
        "target_mismatch": ERR_CONFLICT,
        "ambiguous_instance": ERR_CONFLICT,
        "ambiguous_profile_persona": ERR_CONFLICT,
        "instances_unreadable": ERR_CONFLICT,
        "chat_unavailable": ERR_CONFLICT,
        "authority_unavailable": ERR_HANDLER_FAILED,
        # -- the thing asked for is not there --------------------------------
        ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND: ERR_NOT_FOUND,
        ChatErrorKind.UNKNOWN_CHAT_SESSION: ERR_NOT_FOUND,
        "session_not_found": ERR_NOT_FOUND,
        "session_db_unavailable": ERR_HANDLER_FAILED,
        # -- it is there and it is somebody else's ---------------------------
        ChatErrorKind.PERSONA_INSTANCE_MISMATCH: ERR_CONFLICT,
        ChatErrorKind.FOREIGN_CHAT_SESSION: ERR_CONFLICT,
        ChatErrorKind.RETIRED_PERSONA_INSTANCE: ERR_CONFLICT,
        INSTALLATION_CHANGED: ERR_CONFLICT,
        # ``move``: a turn is running in the chat, so it does not move.
        ChatErrorKind.CHAT_BUSY: ERR_CONFLICT,
        "mint_lock_unavailable": ERR_CONFLICT,
        "conversation_owner_changed": ERR_CONFLICT,
        "conversation_owner_unreadable": ERR_HANDLER_FAILED,
        # -- the runtime could not do it -------------------------------------
        ChatErrorKind.CHAT_SESSION_PERSIST_FAILED: ERR_HANDLER_FAILED,
        ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE: ERR_HANDLER_FAILED,
    }
    # Plain strings out: the map is READ against a refusal's raw ``error_kind``
    # text and is iterated by tests.
    return {str(kind): code for kind, code in codes.items()}


def open_chat_refused(rid: Any, refusal: Any) -> dict:
    """An open-chat refusal on the wire: the open names its kind, the serve picks the code."""

    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS

    code = open_chat_refusal_codes().get(refusal.error_kind, ERR_INVALID_PARAMS)
    return err(rid, code, refusal.message, refusal.data)
