"""Conversation ownership and dispatch evidence; no transport or agent engine."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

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


class TurnState(StrEnum):
    DISPATCHING = "dispatching"
    RUNNING = "running"
    COMPLETED = "completed"
    STOPPED = "stopped"
    FAILED = "failed"
    UNKNOWN = "unknown"


UNSETTLED = (TurnState.DISPATCHING, TurnState.RUNNING, TurnState.UNKNOWN)


def identifier(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 512 or any(ord(c) < 32 for c in value):
        raise ConversationError(ConversationRefusal.INVALID_REQUEST)
    return value


def canonical_json_digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class ConversationScope:
    actor: str
    client: str
    profile: str

    @property
    def key(self) -> str:
        return canonical_json_digest([self.actor, self.client, self.profile])


def conversation_route_id(scope: ConversationScope, key: str) -> str:
    return "conversation-" + canonical_json_digest([scope.key, key])


def caller_actor(caller) -> str:
    return canonical_json_digest({"kind": caller.kind, "device": caller.device_id})


def caller_scope(caller, client: str, profile: str) -> ConversationScope:
    return ConversationScope(caller_actor(caller), identifier(client), identifier(profile))


@dataclass(frozen=True, slots=True)
class ConversationRoute:
    id: str
    owner: str
    profile: str
    cwd: str
    home: str
    native_id: str
    worker_pid: int = 0
    worker_created: float = 0


@dataclass(frozen=True, slots=True)
class TurnReceipt:
    conversation_id: str
    turn_id: str
    digest: str
    state: TurnState
    execution_id: str = ""
    cancel_requested: bool = False
