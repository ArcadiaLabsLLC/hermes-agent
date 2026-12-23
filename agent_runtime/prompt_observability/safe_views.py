"""Bounded, redacted views of what the model was sent and what it cost.

Separate because every field here validates a foreign dict once, at the
boundary, and nothing here reads a store.
"""

from __future__ import annotations

from agent_runtime.chat_media import shown_message
from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.messages import TranscriptRead

from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token

__layer__ = "policy"
__all__ = [
    "DEFAULT_CHAT_HISTORY_LIMIT",
    "SAFE_PREVIEW_LIMIT",
    "_chat_history_context",
    "_safe_preview",
]


SAFE_PREVIEW_LIMIT = 1200


DEFAULT_CHAT_HISTORY_LIMIT = 8


def _chat_history_context(*, session_db: Any | None, session_id: str | None) -> list[dict[str, Any]]:
    if session_db is None or not session_id:
        return []
    try:
        messages = transcript_rows(
            session_db, session_id, TranscriptRead(limit=DEFAULT_CHAT_HISTORY_LIMIT, latest=True)
        )
    except Exception:
        return []
    rows: list[dict[str, Any]] = []
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        role = safe_assignment_token(item.get("role")) or "message"
        content = safe_assignment_text(shown_message(item).get("content"), limit=SAFE_PREVIEW_LIMIT)
        if not content:
            continue
        rows.append(
            {
                "role": "operator" if role == "user" else role,
                "text": _safe_preview(content),
                "timestamp": safe_assignment_text(item.get("created_at") or item.get("timestamp"), limit=80),
                "source": "persona_chat_history",
            }
        )
    return rows


def _safe_preview(text: str) -> str:
    safe = safe_assignment_text(text, limit=SAFE_PREVIEW_LIMIT) or ""
    safe = safe.replace("\r\n", "\n").replace("\r", "\n")
    return safe[:SAFE_PREVIEW_LIMIT]
