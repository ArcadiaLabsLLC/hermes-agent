"""The rows the old engine's turns stored about their prompts, read only: nothing writes one any more.

A row by its id (``runtime.prompt_context.show``, an older turn's saved capture) and a chat's newest one through the
latest-pointer index.
"""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.prompt_observability.locations import prompt_observability_dir, prompt_observability_archive_dir
from agent_runtime.vocabulary import safe_assignment_token

__layer__ = "stores"
__all__ = [
    "load_persisted_context_row",
]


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


