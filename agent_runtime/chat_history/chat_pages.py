"""A saved chat's rows by the page, newest first, in the very shape ``session.resume`` answers them in.

Opening a long chat whole sends all of it at once. A window that opens it with ``omit_messages`` reads its end here,
and older parts when the person scrolls or searches. Upstream's own page (``session.transcript``) answers rows made for
a list of messages: no tool results, no record of which call a result belongs to. A chat's timeline is built from both.
"""

from __future__ import annotations

from typing import Any

from persistence.conversation.messages import TranscriptCursor, TranscriptRead, TranscriptView
from agent_runtime.vocabulary import read_refused_call
from session_rules.turns import MAX_ITERATIONS_SUMMARY_REQUEST, sanitize_context

__layer__ = "lanes"
__all__ = ["read_chat_page"]

#: Rows a page has unless asked for fewer or more (also how many it reads on by), and the most it may be asked for.
PAGE_ROWS, MAX_PAGE_ROWS = 200, 500
#: How far a page is read on to begin with the message its first turn answers: one turn may be longer.
MAX_ROWS = 2000
#: What a row says when it has it. Never ``api_content``, the model's own copy with its runtime notes.
_FIELDS = ("content", "tool_calls", "tool_call_id", "tool_name", "reasoning", "finish_reason", "display_kind",
           "display_metadata")


def read_chat_page(params: dict[str, Any], *, session_id: str | None) -> dict[str, Any]:
    """RPC ``chat_page {session_id, limit?, cursor?}`` -> ``{session_id, messages, next_cursor}``: the chat's last rows,
    or the ones before *cursor*, oldest first; ``next_cursor`` null once the first row is there. The gateway has checked
    that the connection may read that chat; a cursor of another chat is refused."""

    from hermes_constants import get_hermes_home
    from persistence_assembly import open_persistence_reader

    limit, token = params.get("limit", PAGE_ROWS), params.get("cursor")
    if not session_id or type(limit) is not int or not 1 <= limit <= MAX_PAGE_ROWS:
        raise ValueError(f"chat_page reads one chat: its session_id, and 1 to {MAX_PAGE_ROWS} rows")
    with open_persistence_reader(get_hermes_home()) as db:
        tip = db.lineage.resolve_resume_target(session_id)

        def older(rows: int, before: TranscriptCursor | None) -> tuple[list[Any], TranscriptCursor | None]:
            page = db.messages.read_transcript_page(tip, TranscriptRead(
                view=TranscriptView.DISPLAY, include_lineage=True, latest=True, limit=rows, before_cursor=before))
            return list(page.rows), page.next_cursor if page.has_more and page.rows else None

        rows, before = older(limit, TranscriptCursor.decode(token) if token is not None else None)
        # MUTATION: stop at the first page and test_a_chat_compressed_twice begins inside a turn.
        while before is not None and not _opens_a_turn(rows[0]) and len(rows) < MAX_ROWS:
            end = before
            more, before = older(PAGE_ROWS, end)
            opener = next((at for at in reversed(range(len(more))) if _opens_a_turn(more[at])), 0)
            if opener:  # read again from there on, for the cursor of that row
                more, before = older(len(more) - opener, end)
            rows[:0] = more
        live = set(db.messages.active_message_ids(tip))
    return {"session_id": session_id, "messages": [_paged_row(row, live=row.id in live) for row in rows],
            "next_cursor": before.encode() if before is not None else None}


def _opens_a_turn(row: Any) -> bool:
    marks = row.display_metadata or {}
    if row.role != "user" or row.display_kind == "steer" or marks.get("steering") or marks.get("model_only"):
        return False
    # Hermes asked its model for the closing words, inside the turn.
    # MUTATION: count it and test_a_page_begins_with_the_message_its_first_turn_answers begins at that request.
    return bool(marks.get("submission_id")) or not str(row.content).startswith(MAX_ITERATIONS_SUMMARY_REQUEST)


def _paged_row(row: Any, *, live: bool) -> dict[str, Any]:
    shown = {"row_id": int(row.id), "role": row.role, "timestamp": row.timestamp}
    if row.platform_message_id:
        shown["message_id"] = row.platform_message_id
    if not live:
        # MUTATION: leave it out and test_a_chat_compressed_twice's row is not the opened chat's.
        shown["archived"] = True  # a summary took it in: shown, but no undo, retry or rewind names it
    shown |= {key: value for key in _FIELDS if (value := getattr(row, key)) is not None}
    if row.role in ("user", "assistant") and isinstance(row.content, str):
        # As upstream reads a conversation: no recalled memory that leaked into the words.
        # MUTATION: keep the stored words and test_a_chat_compressed_twice's row is not the opened chat's.
        shown["content"] = sanitize_context(row.content).strip()
    elif row.role == "tool" and (refused := read_refused_call(row.content)) is not None:
        # MUTATION: leave it out and test_a_write_under_look_only_says_the_level_stopped_it reads no reason later.
        shown |= {"content": refused.result(), "refused": refused.fields()}
    return shown
