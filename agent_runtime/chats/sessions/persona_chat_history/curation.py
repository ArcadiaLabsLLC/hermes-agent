"""A session's persisted rows curated into the operator transcript, with its revision and cursor.

Separate because it is the transcript's one policy: which row renders, as
which role, in which order, and what the redaction verdict is. This module
reads the rows and walks them; the per-role steps are ``ROLE_CURATORS``
(``role_curators``, one curator per transcript role), the steps every row
shares and the accumulators across rows are :class:`CurationState`
(``curation_state``), and an unchanged chat's answer is kept by the curation
memo (``curation_memo``).
"""

from __future__ import annotations

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.messages import TranscriptRead, TranscriptView

import base64
import hashlib
import json
from types import MappingProxyType
from typing import Any, Mapping

from agent_runtime.chat_turn import CHECKPOINT_TRIGGER_TIMER, CHECKPOINT_TRIGGER_TOOL_GATE
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.chats.sessions.persona_chat_history.curation_memo import _CURATION_MEMO, _curation_memo_key
from agent_runtime.chats.sessions.persona_chat_history.curation_state import CurationState
from agent_runtime.chats.sessions.persona_chat_history.role_curators import ROLE_CURATORS
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    CHAT_READ_FAILED,
    MessageRole,
    CHAT_READ_UNAVAILABLE,
    CHAT_REDACTION_UNKNOWN,
    PERSONA_RUNTIME_NOTICE_KIND,
    RUNTIME_NOTICE_ITERATION_LIMIT,
    logical_persona_chat_client_message_id,
)

__layer__ = "stores"
__all__ = [
    "_decode_history_cursor",
    "_encode_history_cursor",
    "_history_revision",
    "_safe_curated_messages",
]


def _safe_curated_messages(
    session_db: Any | None,
    *,
    session_id: str,
    preview: bool = True,
) -> tuple[list[dict[str, Any]], str, dict[str, Any] | None]:
    """Return every redaction-safe operator-facing row for one logical chat.

    Snapshot callers continue to take a bounded tail through
    :func:`_safe_recent_messages`; the on-demand authority pages this complete
    ordered list with opaque cursors.

    Third element: ``None`` when the transcript was READ, otherwise a typed
    ``{"error_kind", "detail"}`` block naming why it was not. It is the only
    thing separating "this chat is empty" from "this chat could not be opened" —
    both used to arrive as ``[], "safe"``. Reachable against a live SQLite file
    under a running serve: lock contention, corruption, schema drift.
    """

    if session_db is None:
        return (
            [],
            CHAT_REDACTION_UNKNOWN,
            {
                "error_kind": CHAT_READ_UNAVAILABLE,
                "detail": "no SessionDB is bound for this runtime, so this chat's transcript was never read",
            },
        )
    try:
        raw_messages = _read_raw_messages(session_db, session_id)
        try:
            memo_key = _curation_memo_key(session_db, session_id, raw_messages, preview=preview)
        except Exception:  # a key that cannot be read is no memo, never a failed transcript read
            memo_key = None
        if memo_key is not None and (hit := _CURATION_MEMO.get(session_id, memo_key)) is not None:
            return hit
        state = CurationState.for_session(session_id, session_db=session_db, raw_messages=raw_messages)
    except Exception as exc:
        return (
            [],
            CHAT_REDACTION_UNKNOWN,
            {
                "error_kind": CHAT_READ_FAILED,
                "detail": safe_assignment_text(
                    f"{type(exc).__name__}: {exc}", limit=240
                )
                or type(exc).__name__,
            },
        )
    state.preview = preview
    # Curate the agent's raw working transcript into an operator-facing one.
    # The bound session is the agent's internal session, so its raw rows are
    # verbose tick-context prompts (role=user) and serialized decision dicts
    # (role=assistant) plus tool/system noise. We surface only clean operator
    # turns and decision summaries; scaffolding/tool/system rows are dropped —
    # a role with no curator in ``ROLE_CURATORS`` is skipped by the table.
    for index, raw in enumerate(raw_messages or []):
        if not isinstance(raw, dict):
            continue
        raw = _typed_iteration_limit_nudge(raw, state.turn_records_by_message)
        role = MessageRole.from_wire(raw.get("role"))
        curator = ROLE_CURATORS.get(role) if role is not None else None
        if curator is not None:
            state.curate(index, raw, curator)
    # Third element ``None``: the transcript WAS read, so "safe" here is an
    # observation about content that actually passed through the redactor.
    result = (state.finish(), "redacted" if state.redacted else "safe", None)
    if memo_key is not None:
        _CURATION_MEMO.put(session_id, memo_key, result)
    return result


#: How the tool-iteration limit's summary request reads in the transcript: a harness notice, not
#: the operator's own message (RT-ITERATION-LIMIT-NUDGE-STORED-AS-USER).
_ITERATION_LIMIT_NOTICE = MappingProxyType({
    "display_text": "Tool-iteration limit reached", "notification_category": "diagnostic", "steering": True,
    "notice_code": RUNTIME_NOTICE_ITERATION_LIMIT,
})


#: The journal's ``budget_trigger`` values that say the turn's wall-budget CHECKPOINT engaged — and with
#: it ``turn_token_budget.drain_iteration_budget``, which is what makes upstream ask for the iteration-limit
#: summary (``settle._budget_metadata``; ``wall_budget_checkpoint`` is its fallback spelling).
_CHECKPOINT_TRIGGERS = frozenset({CHECKPOINT_TRIGGER_TIMER, CHECKPOINT_TRIGGER_TOOL_GATE, "wall_budget_checkpoint"})


def _typed_iteration_limit_nudge(
    raw: dict[str, Any], turn_records_by_message: Mapping[str, Mapping[str, Any]] = MappingProxyType({}),
) -> dict[str, Any]:
    """The iteration-limit nudge row, typed as a runtime notice; any other row unchanged.

    Upstream ``handle_max_iterations`` appends the nudge as a plain role-user row whose content is
    :data:`agent.context_compressor.MAX_ITERATIONS_SUMMARY_REQUEST` — the stable key the compaction
    recognizers read it by, too. Typing it here, on read, keeps the upstream file at its own bytes
    (FH-UPSTREAM-FOOTPRINT-UNLEDGERED-AUX-UNAVAILABLE); a row already typed is left alone.

    A turn whose wall-budget checkpoint engaged drained its iteration budget to stop new tool work,
    so the summary request is the checkpoint's mechanism, not a limit the turn hit: it is hidden, and
    the checkpoint's own notice is the turn's account (RT-CHECKPOINT-DRAIN-NUDGE-TYPED-AS-ITERATION-LIMIT).
    """

    if raw.get("display_kind") or raw.get("role") != "user":
        return raw
    from agent.context_compressor import MAX_ITERATIONS_SUMMARY_REQUEST

    if raw.get("content") != MAX_ITERATIONS_SUMMARY_REQUEST:
        return raw
    turn = logical_persona_chat_client_message_id(safe_assignment_text(raw.get("platform_message_id"), limit=240))
    record = turn_records_by_message.get(str(turn or "")) or {}
    # MUTATION: drop this arm and test_runtime_notice_transcript's checkpoint-drain row reddens.
    if record.get("budget_trigger") in _CHECKPOINT_TRIGGERS:
        return {**raw, "display_kind": "hidden"}
    return {**raw, "display_kind": PERSONA_RUNTIME_NOTICE_KIND, "display_metadata": dict(_ITERATION_LIMIT_NOTICE)}


def _read_raw_messages(session_db: Any, session_id: str) -> Any:
    """The chat's persisted rows across its native compression lineage (raises on a failed read)."""

    from agent_runtime.chat_media import shown_message
    from agent_runtime.chats.sessions.chat_session_policy import is_canonical_session_persistence
    from agent_runtime.upstream_doors import session_store

    try:
        native_tip = session_store(session_db).lineage.resolve_resume_target(session_id)
    except Exception:
        native_tip = session_id
    if is_canonical_session_persistence(session_db):
        # Display history includes archived compression rows and exact stored
        # bodies. Model replay deliberately omits/normalizes those records.
        rows = transcript_rows(
            session_db, native_tip, TranscriptRead(view=TranscriptView.DISPLAY, include_lineage=True)
        )
    else:
        rows = transcript_rows(session_db, session_id)
    # MUTATION: return ``rows`` and a chat's history and its search show an attached file's text and path.
    return [shown_message(row) for row in rows]


def _history_revision(
    session_id: str,
    messages: list[dict[str, Any]],
    *,
    session_db: Any | None = None,
) -> str:
    """Stable revision for cache invalidation without exposing transcript text."""

    if session_db is not None:
        try:
            from agent_runtime.chats.sessions.persona_chat_continuity.wire import native_history_revision

            return native_history_revision(session_db, session_id)
        except Exception:
            pass
    payload = json.dumps(messages, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{session_id}:{digest}"


def _encode_history_cursor(session_id: str, before_id: str) -> str:
    payload = json.dumps(
        {"v": 1, "session_id": session_id, "before_id": before_id},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_history_cursor(value: str) -> dict[str, Any] | None:
    try:
        token = str(value or "").strip()
        padded = token + "=" * (-len(token) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if not isinstance(decoded, dict) or decoded.get("v") != 1:
            return None
        if not safe_assignment_text(decoded.get("before_id"), limit=160):
            return None
        return decoded
    except Exception:
        return None
