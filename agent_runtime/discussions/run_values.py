"""Shared run identity and safe refusal values."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from .definitions import DefinitionError, ParticipantRef

__layer__ = "stores"


class DiscussionError(ValueError):
    def __init__(self, reason: str, **details: Any) -> None:
        self.reason, self.details = reason, details
        super().__init__(reason.replace("_", " "))


def encode(value: Mapping[str, Any]) -> str:
    """Canonical JSON: the one spelling every digest and stored document uses."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def text(value: Any, *, field: str, max_bytes: int = 12000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DefinitionError("invalid_text", field)
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise DefinitionError("invalid_text", field) from exc
    if size > max_bytes or "\x00" in value:
        raise DefinitionError("invalid_text", field)
    return value.strip()


def digest(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(encode(value).encode("utf-8")).hexdigest()


def member_id(ref: ParticipantRef) -> str:
    return "m-" + digest(ref.to_dict())[:24]


def discussion_run_id(scope: str, key: str) -> str:
    return "discussion-" + digest({"workspace_id": scope, "key": key})[:24]


def native_session_id(run_id: str, instance_id: str) -> str:
    # Native ownership parser uses the final twelve hex characters.
    suffix = digest({"run_id": run_id, "instance_id": instance_id})[:12]
    return f"persona_chat_{instance_id}_{suffix}"


_MISSING = {"workspace_not_found": "workspace_id", "run_not_found": "run_id",
            "member_not_found": "member_id", "instance_not_found": "instance_id",
            "task_not_found": "task_id", "attempt_not_found": "task_id"}
_FIELDS = {**_MISSING, "workspace_archived": "workspace_id", "managed_model_default": "save_default", "stale_revision": "expect_revision", "idempotency_conflict": "idempotency_key",
           "table_busy": "table_id", "no_loaded_preset": "table_id", "instance_busy": "participant",
           "clarification_changed": "native_id", "stale_attempt": "native_id", "approval_expired": "request_id",
           "invalid_approval_response": "result.choice", "model_unavailable": "model_id",
           "invalid_reasoning_effort": "reasoning_effort", "reasoning_unsupported": "reasoning_effort",
           "reasoning_capabilities_unavailable": "reasoning_effort", "invalid_limit": "limit"}
_UNAVAILABLE = {"discussion_service_unavailable", "runtime_stopping", "storage_unavailable",
                "authority_unavailable", "response_too_large", "operation_outcome_unknown",
                "unsupported_schema", "unsupported_run_schema", "unsupported_attempt_schema",
                "corrupt_definition", "roster_unreadable", "session_db_unavailable"}
_CONFLICT = {"scope_denied", "stale_revision", "idempotency_conflict", "definition_deleted",
             "table_busy", "no_loaded_preset", "capacity_exceeded", "revision_exhausted"}


def discussion_refusal(exc, operation):
    """One machine result for both families, with no unreviewed values echoed."""
    reason = exc.reason
    if reason in _UNAVAILABLE:
        code = -32000
    elif reason in _MISSING or reason == "definition_not_found":
        code = 4001
    elif (isinstance(exc, DefinitionError) and reason not in _CONFLICT) or reason.startswith("invalid_"):
        code = -32602
    else:
        code = 4090
    data = {"reason": reason}
    field = getattr(exc, "field", None) or exc.details.get("field") or _FIELDS.get(reason)
    if field == "definition_id":
        field = "preset_id" if operation.startswith("preset.") else "table_id"
    if field and reason != "scope_denied":
        data["field"] = field
    for key in ("current_revision", "required", "capacity"):
        if key in exc.details and reason != "scope_denied":
            data[key] = exc.details[key]
    return code, data
