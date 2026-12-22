"""The rows the old engine's turns stored about their prompts, read only: nothing writes one any more.

A row by its id (``runtime.prompt_context.show``, an older turn's saved capture), a chat's newest one through the
latest-pointer index, and the newest rows of every chat for the agent files a device may open.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.prompt_observability.locations import prompt_observability_dir, prompt_observability_archive_dir, prompt_observability_index_path
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token

__layer__ = "stores"
__all__ = [
    "load_chat_latest_context_row",
    "load_latest_prompt_observability_contexts",
    "load_persisted_context_row",
]


def _lane_key_for_row(row: dict[str, Any]) -> tuple[str, str]:
    """The (instance, session) retention/index lane a persisted row belongs to."""

    return (
        safe_assignment_token(row.get("persona_instance_id")) or "",
        safe_assignment_text(row.get("session_id"), limit=200) or "",
    )


def _load_prompt_observability_index() -> dict[str, Any] | None:
    """The latest-pointer index, or ``None`` when absent/corrupt.

    ``None`` reads as no rows. Never raises."""

    path = prompt_observability_index_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return None
    return data


def load_persisted_context_row(context_id: str) -> dict[str, Any] | None:
    """One persisted observability row by id — live dir first, then the C2
    archive. Archive-never-delete means retention MOVES rows; the fetch lane
    (``harness prompt-context show``) must keep resolving them. Honest ``None``
    on absence/corruption, never a fabricated row."""

    token = safe_assignment_token(context_id)
    if not token:
        return None
    for root in (prompt_observability_dir(), prompt_observability_archive_dir()):
        path = root / f"{token}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


def load_chat_latest_context_row(persona_instance_id: str, session_id: str) -> dict[str, Any] | None:
    """One chat's newest persisted observability row, through the latest-pointer index.

    The chat is the index's lane, ``(persona_instance_id, session_id)``; both are
    required, so another persona's chat (the same ``session_id`` under a different
    instance) is a different lane and answers ``None``. The lane's ids are tried
    newest-first and a row is returned only when it names that same lane. An absent
    or corrupt index is an honest ``None`` (no glob: the next persist rebuilds the
    index, its one owner); this read never writes."""

    lane = (safe_assignment_token(persona_instance_id) or "",
            safe_assignment_text(session_id, limit=200) or "")
    if not all(lane):
        return None
    index = _load_prompt_observability_index()
    entries = index.get("entries", []) if index is not None else []
    entry = next((candidate for candidate in entries if isinstance(candidate, dict) and (
        str(candidate.get("instance_id") or ""), str(candidate.get("session_id") or "")) == lane), None)
    if entry is None:
        return None
    for context_id in entry.get("context_ids", []):
        row = load_persisted_context_row(str(context_id or ""))
        if row is not None and _lane_key_for_row(row) == lane:
            return row
    return None


def load_latest_prompt_observability_contexts(*, admits=None) -> list[dict[str, Any]]:
    root = prompt_observability_dir()
    if not root.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json"), key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True):
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            import json

            data = json.loads(raw)
        except Exception:
            continue
        if isinstance(data, dict) and safe_assignment_token(data.get("context_id")):
            if admits is not None and not admits(data.get("session_id")):
                continue
            rows.append(data)
        if len(rows) >= 50:
            break
    return rows
