"""An event-log cursor as text: ``<journal id>:<logical offset>``, written and read back.

The words only; reading the log after a cursor is the store's (``agent_runtime.store.event_cursor``).
"""

from __future__ import annotations

__layer__ = "models"

__all__ = ["format_cursor", "parse_cursor"]


def format_cursor(journal: str, offset: int) -> str:
    return f"{journal}:{int(offset)}"


def parse_cursor(cursor: str) -> tuple[str, int] | None:
    """``(journal_id, offset)``, or ``None`` for a string that is not a cursor."""

    journal, sep, offset = cursor.rpartition(":")
    if not sep or not journal or not offset.isdigit():
        return None
    return journal, int(offset)
