"""The native conversation lane's refusals; no transport or agent engine."""
from __future__ import annotations

from enum import StrEnum

__layer__ = "models"


class ConversationRefusal(StrEnum):
    INVALID_REQUEST = "invalid_request"
    UNAVAILABLE = "conversation_unavailable"
    WRONG_OWNER = "conversation_owner_changed"
    BUSY = "conversation_busy"
    UNKNOWN = "turn_outcome_unknown"
    CONFLICT = "idempotency_conflict"
    WORKER_LOST = "conversation_worker_lost"
    RUNTIME_STOPPING = "runtime_stopping"
    NATIVE_REFUSAL = "native_refusal"
    RESPONSE_TOO_LARGE = "response_too_large"
    FILE_UNSUPPORTED = "file_unsupported"
    FILE_OVERSIZE = "file_oversize"
    FILE_INVALID = "file_invalid"
    MIGRATED = "conversation_migrated"


class ConversationError(ValueError):
    def __init__(self, reason: ConversationRefusal, *, native_code: int | None = None, native_data: dict | None = None,
                 native_message: str | None = None):
        # native_data: the worker's own JSON-RPC ``error.data`` (its typed refusal), carried to
        # the caller's error reply (RT-NATIVE-PEER-DROPS-ERROR-DATA). native_message: its
        # ``error.message``, for a caller's log (never shown: it may name internals).
        self.reason, self.native_code, self.native_data = reason, native_code, native_data
        self.native_message = native_message
        super().__init__(reason.value)
