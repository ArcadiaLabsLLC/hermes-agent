"""The words a refused chat request answers with: ``execution_state`` (how it ended) and ``error_kind`` (why).

Eternia reads both by their exact spelling, so changing a value here changes the wire."""

from __future__ import annotations

from enum import StrEnum

__layer__ = "models"
__all__ = ["ChatErrorKind", "ExecutionState"]


class ExecutionState(StrEnum):
    """How a refused request ended."""

    #: Its target was retired.
    REFUSED = "refused"
    #: The request itself cannot be admitted (bad persona, foreign chat, relay limits).
    REJECTED = "rejected"


class ChatErrorKind(StrEnum):
    """Why a chat request was refused."""

    INVALID_REQUEST = "invalid_request"
    UNSUPPORTED_PERSONA = "unsupported_persona"
    PERSONA_INSTANCE_NOT_FOUND = "persona_instance_not_found"
    RETIRED_PERSONA_INSTANCE = "retired_persona_instance"
    UNKNOWN_CHAT_SESSION = "unknown_chat_session"
    FOREIGN_CHAT_SESSION = "foreign_chat_session"
    CHAT_SESSION_PERSIST_FAILED = "chat_session_persist_failed"
    #: The turn's model call may have happened and no reply was recorded: sending again needs a new id.
    CHAT_TURN_MAY_HAVE_RUN = "chat_turn_may_have_run"
