"""THE persona-chat wire boundary: what the model receives on this lane, and its accounting."""

from __future__ import annotations

from agent_runtime.upstream_doors import conversation_messages, session_record_row
from persistence.conversation.messages import ConversationRequest

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text

from agent_runtime.chats.sessions.persona_chat_continuity.bounds import (
    CONTENT_BOUND_PARTS, ContentBoundNote,
    redacted_chat_text, _redacted_content, bound_composed_user_content,
)
from agent_runtime.chats.sessions.persona_chat_continuity.content import content_text_chars, redact_native_content, redact_native_metadata

__layer__ = "policy"

logger = logging.getLogger(__name__)


#: Name of the boundary, for logs and typed drift rows. One spelling, so a
#: search for "who decided what the model sees on this lane" lands in one place.
WIRE_BOUNDARY = "persona_chat.native_wire_row"

#: The provider wire's message roles — a BOUNDARY vocabulary (the OpenAI message
#: shape this lane submits), read by name at the boundary checks below. Not
#: ``persona_chat_history``'s ``WIRE_ROLES``, which maps roles onto the
#: projection's ``MessageRole``: that is a different question.
WIRE_ROLE_SYSTEM = "system"
WIRE_ROLE_USER = "user"
WIRE_ROLE_ASSISTANT = "assistant"
WIRE_ROLE_TOOL = "tool"
WIRE_ROLE_NAMES = frozenset({WIRE_ROLE_SYSTEM, WIRE_ROLE_USER, WIRE_ROLE_ASSISTANT, WIRE_ROLE_TOOL})


@dataclass(frozen=True, slots=True)
class WireBoundaryRow:
    """What the persona-chat boundary put ON THE WIRE, and what it cost.

    ``row`` is the value the flush writes back into the LIVE actor's message
    list, so it is what the next provider call submits — not merely what gets
    persisted. The remaining fields exist so that claim is checkable rather than
    asserted in a comment.
    """

    row: dict[str, Any]
    notes: tuple[ContentBoundNote, ...] = ()
    #: String-leaf characters in the content handed to the boundary, before redaction.
    submitted_chars: int = 0
    #: Length after redaction — the input the BOUND was actually applied to.
    #: Redaction is a separate, intended transform; separating the two keeps a
    #: redacted secret from masquerading as an unaccounted bound loss.
    redacted_chars: int = 0
    #: Length of what goes to the model.
    wire_chars: int = 0

    @property
    def bounded(self) -> bool:
        return bool(self.notes)

    @property
    def accounted_loss(self) -> int:
        """Characters the notes explain, counting only the CONTENT parts.

        Only runtime envelope notes explain content loss.
        """

        return sum(
            max(0, note.original_chars - note.bounded_chars)
            for note in self.notes
            if note.part in CONTENT_BOUND_PARTS
        )


    @property
    def unaccounted_loss(self) -> int:
        """Characters that left between submission and the wire with NOTHING naming them.

        THE INVARIANT. Every character the boundary removes must be explained by
        a typed note or by redaction. A non-zero residue means content is
        reaching the model in a shape no receipt describes — the 2026-08-09
        class, where a bound that read as persistence-only silently governed the
        prompt and the receipt could only report it after the fact.
        """

        return max(0, self.redacted_chars - self.wire_chars - self.accounted_loss)

    @property
    def holds(self) -> bool:
        return self.unaccounted_loss == 0

    def drift_row(self) -> dict[str, Any] | None:
        """The fail-loud typed row, or ``None`` when the invariant holds.

        A ROW rather than a raised assertion, deliberately — see
        :func:`record_wire_boundary_drift`.
        """

        if self.holds:
            return None
        return {
            "boundary": WIRE_BOUNDARY,
            "role": str(self.row.get("role") or ""),
            "submitted_chars": self.submitted_chars,
            "redacted_chars": self.redacted_chars,
            "wire_chars": self.wire_chars,
            "accounted_loss": self.accounted_loss,
            "unaccounted_loss": self.unaccounted_loss,
            "notes": [
                {
                    "part": note.part,
                    "action": note.action,
                    "original_chars": note.original_chars,
                    "bounded_chars": note.bounded_chars,
                    "limit": note.limit,
                }
                for note in self.notes
            ],
        }


def record_wire_boundary_drift(bound: WireBoundaryRow) -> dict[str, Any] | None:
    """Report an unaccounted wire loss loudly, and keep the turn alive.

    WHY A TYPED ROW AND NOT AN ASSERTION. This runs inside the crash-resilience
    persist, on the live agent turn loop, BEFORE the first provider call of the
    turn. Raising here would convert an accounting bug into a lost turn on a
    conversation that is otherwise fine — strictly worse than the drift being
    reported, and it would do so in the one place a user cannot retry cheaply.
    The hard equality assertion lives where it is free: the unit tests over the
    pure boundary, which is the seam the invariant actually belongs to.

    Operator composition and redaction can still shorten content. The invariant
    is that every character of the difference is named, not that every role
    inherits a common size ceiling.
    """

    row = bound.drift_row()
    if row is None:
        return None
    logger.error(
        "persona chat wire boundary lost %d unaccounted chars on a %s row "
        "(submitted=%d redacted=%d wire=%d accounted=%d) — the model is being "
        "sent content no receipt describes",
        row["unaccounted_loss"],
        row["role"] or "?",
        row["submitted_chars"],
        row["redacted_chars"],
        row["wire_chars"],
        row["accounted_loss"],
    )
    return row




def native_wire_row(message: dict[str, Any]) -> WireBoundaryRow:
    """THE persona-chat wire boundary.

    The persistence adapter writes this projection back into live messages.
    It redacts sensitive values and preserves tool structure and ordering ids.
    Only composed operator content has fork-owned bounds. Upstream sizes results
    through its own three layers (tool caps, spillover, aggregate budgets), and
    also owns context compression. This projection must not clip results, replies,
    system content or canonical tool-call arguments a second time.

    Applying this more than once is stable, so warm memory and cold persistence
    share the same boundary without representation drift or filesystem writes.
    """

    role = str(message.get("role") or "").strip().lower()
    if role not in WIRE_ROLE_NAMES:
        role = WIRE_ROLE_ASSISTANT
    # Named `submitted`, not `raw`: the loop over `tool_calls` below rebinds
    # `raw` per call, and the two must not be the same name.
    submitted = message.get("content")
    # The operator user row is the ONE composed row on this lane — a join of
    # three parts with three different contracts — so it is bounded per part
    # (see :func:`bound_composed_user_content`). Other roles retain upstream's
    # result/context policy; redaction does not introduce another size budget.
    bounded = None
    if isinstance(submitted, str):
        bounded = bound_composed_user_content(submitted) if role == WIRE_ROLE_USER else _redacted_content(submitted)
    content = bounded.text if bounded is not None else redact_native_content(submitted)
    # Upstream owns the message shape (reasoning, compression, durable identity
    # and repair metadata). Change our fields without rebuilding its allowlist.
    result: dict[str, Any] = {**message, "role": role, "content": content}
    result.update(redact_native_metadata(message))
    for key in (
        "tool_call_id",
        "tool_name",
        "finish_reason",
        "platform_message_id",
        "client_message_id",
        "turn_id",
        "root_chat_session_id",
    ):
        raw_value = message.get(key)
        if key == "platform_message_id" and raw_value is None:
            raw_value = message.get("message_id")
        value = safe_assignment_text(raw_value, limit=240)
        if value:
            result[key] = value
        else:
            result.pop(key, None)
    notes = bounded.notes if bounded is not None else ()
    calls = message.get("tool_calls")
    result.pop("tool_calls", None)
    if isinstance(calls, list):
        safe_calls: list[dict[str, Any]] = []
        for raw in calls:
            if not isinstance(raw, dict):
                continue
            function = raw.get("function") if isinstance(raw.get("function"), dict) else {}
            call_id = safe_assignment_text(raw.get("id"), limit=240)
            name = safe_assignment_text(function.get("name") or raw.get("name"), limit=240)
            if not call_id or not name:
                continue
            arguments = redacted_chat_text(function.get("arguments"))
            safe_calls.append(
                {
                    **raw,
                    "id": call_id,
                    "type": "function",
                    "function": {**function, "name": name, "arguments": arguments},
                }
            )
        if safe_calls:
            result["tool_calls"] = safe_calls
    return WireBoundaryRow(
        row=result,
        notes=notes,
        submitted_chars=content_text_chars(submitted),
        redacted_chars=bounded.source_chars if bounded is not None else content_text_chars(content),
        wire_chars=content_text_chars(content),
    )


def safe_native_message(message: dict[str, Any]) -> dict[str, Any]:
    """The boundary's row, for callers that do not need the accounting.

    Kept as the name every existing call site already uses; the accounting lives
    on :func:`native_wire_row`. Callers that write this result back into a LIVE
    message list — which makes it the wire, not merely the record — should use
    the typed form and report drift.
    """

    return native_wire_row(message).row


def safe_native_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    abandoned = {
        str(item.get("client_message_id"))
        for item in messages
        if isinstance(item, dict) and item.get("abandoned")
    }
    normalized = [
        safe_native_message(raw)
        for raw in messages
        if isinstance(raw, dict)
        and str(raw.get("client_message_id") or "") not in abandoned
    ]
    # Compression children contain the protected current turn as well as the
    # preserved parent transcript. Folding a multi-pass lineage can therefore
    # surface byte-identical copies of one logical user/reply row. Collapse
    # only rows that share the stable client/role/payload identity; distinct
    # compaction summaries and tool-call messages remain intact.
    deduped: list[dict[str, Any]] = []
    seen_logical_rows: set[tuple[str, str, str]] = set()
    for item in normalized:
        client_message_id = str(item.get("client_message_id") or "")
        if client_message_id:
            logical_client_id = re.sub(r":assistant:\d+$", "", client_message_id)
            payload = json.dumps(
                {
                    "content": item.get("content"),
                    "tool_calls": item.get("tool_calls"),
                    "tool_call_id": item.get("tool_call_id"),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            key = (item["role"], str(item.get("message_uid") or logical_client_id), payload)
            if key in seen_logical_rows:
                continue
            seen_logical_rows.add(key)
        deduped.append(item)
    normalized = deduped
    available_results = {
        str(item.get("tool_call_id"))
        for item in normalized
        if item.get("role") == WIRE_ROLE_TOOL and item.get("tool_call_id")
    }
    safe: list[dict[str, Any]] = []
    live_tool_ids: set[str] = set()
    for item in normalized:
        if item["role"] == WIRE_ROLE_ASSISTANT:
            paired_calls = [
                call
                for call in item.get("tool_calls", [])
                if str(call.get("id") or "") in available_results
            ]
            if paired_calls:
                item["tool_calls"] = paired_calls
                live_tool_ids.update(str(call["id"]) for call in paired_calls)
            else:
                item.pop("tool_calls", None)
        if item["role"] == WIRE_ROLE_TOOL and item.get("tool_call_id") not in live_tool_ids:
            continue
        safe.append(item)
    return safe


def native_lineage_summary(session_db: Any, root_session_id: str) -> dict[str, Any]:
    """Resolve a root's current native tip and validated compression depth."""

    from agent_runtime.upstream_doors import session_store

    root = safe_assignment_text(root_session_id, limit=240)
    tip = session_store(session_db).lineage.resolve_resume_target(root)
    current = tip
    depth = 0
    seen: set[str] = set()
    while current and current != root:
        if current in seen:
            raise ValueError(f"cyclic persona chat lineage for {root}")
        seen.add(current)
        row = session_record_row(session_db, current)
        if not isinstance(row, dict):
            raise ValueError(f"missing persona chat lineage node {current}")
        parent = safe_assignment_text(row.get("parent_session_id"), limit=240)
        if not parent:
            raise ValueError(f"persona chat tip {tip} does not descend from {root}")
        current = parent
        depth += 1
    return {"active_session_id": tip, "continuation_depth": depth}


def native_history_revision(session_db: Any, root_session_id: str) -> str:
    from agent_runtime.upstream_doors import session_store

    tip = session_store(session_db).lineage.resolve_resume_target(root_session_id)
    history = conversation_messages(
        session_db, tip, ConversationRequest(repair_alternation=True, include_lineage=True)
    )
    return native_history_revision_of(tip, history)


def native_history_revision_of(tip: str, history: list[dict[str, Any]] | None) -> str:
    """The revision of a lineage already read: ``tip`` and its ancestor-inclusive history.

    ``native_history_revision`` is this over a fresh read; a caller that has just read the
    same lineage hands it here instead of reading it again.
    """

    return native_history_revision_of_safe(tip, safe_native_history(history or []))


def native_history_revision_of_safe(tip: str, safe_history: list[dict[str, Any]]) -> str:
    """The revision of ``safe_native_history(history)`` already computed by the caller."""

    payload = json.dumps(safe_history, sort_keys=True, separators=(",", ":"))
    return f"{tip}:{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"
