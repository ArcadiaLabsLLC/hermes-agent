"""What was said in a chat, as text: a page of it, or the messages that hold some words.

For an agent that reads a thread (``agent_chat_open``, ``peer.thread.read``) and for the last line a chat's list row
shows. A person's row is read without the context the turn added to it, their pictures as ``MEDIA:`` lines, a file by
name, and every text through the secret mask. Only the stored rows are read, never a turn's record: a turn that ended
without a reply has no line here.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

from agent_runtime.chats import ChatNotFound, open_chat
from agent_runtime.chat_history.text import _curate_chat_message_text, safe_display_body_text
from agent_runtime.upstream_doors import transcript_rows
from agent_runtime.vocabulary import iso_timestamp, safe_assignment_text
from persistence.conversation.messages import TranscriptRead, TranscriptView

__layer__ = "stores"
__all__ = ["chat_lines", "last_line", "read_thread", "stored_messages"]

#: Messages on one page, and hits, at most; the longest search; and characters of one message on a page.
_PAGE_MAX, _HITS_MAX, _QUERY_MAX_CHARS, _MESSAGE_CHARS = 40, 20, 200, 20_000
#: Characters of a hit's text on either side of the first word found.
_SNIPPET_CONTEXT = 80
#: Rows from a chat's end its last line is looked for in, one after the other; a turn's tool steps can fill the first.
_ENDS = (4, 40, 400, None)


def read_thread(session_id: str, *, limit: Any = None, before: str | None = None, query: str | None = None,
                session_db: Any | None = None) -> dict[str, Any]:
    """The newest ``messages`` of the chat, or its ``hits`` for *query* (every word, any case, newest first), ending
    before the message *before*. ``next_before`` goes on to older ones; a hit's ``open_before`` opens the page that
    ends at it. ``ok: False`` with an ``error_kind`` when the chat was not read: never an empty answer. Checks no
    account: the lane's own guard does (``read_chat_lane_tail``)."""

    words = sorted({word.casefold() for word in (query or "").split()})
    if query is not None and (not words or len(query) > _QUERY_MAX_CHARS):
        return _unread("invalid_request", f"query needs 1 to {_QUERY_MAX_CHARS} characters of words")
    try:
        with open_chat(session_id) if session_db is None else nullcontext((None, session_db)) as (_, db):
            rows, status = chat_lines(db, session_id)
    except ChatNotFound as exc:
        return _unread(exc.reason, "This chat is no longer saved.")
    except Exception as exc:
        return _unread("session_db_read_failed", safe_assignment_text(f"{type(exc).__name__}: {exc}", limit=240))
    end = len(rows) if not before else next((i for i, row in enumerate(rows) if row["id"] == before), None)
    if end is None:
        return _unread("invalid_cursor", "before names no message of this chat")
    found = [i for i in range(end) if not words or all(word in rows[i]["text"].casefold() for word in words)]
    kept = found[-_at_most(limit, _HITS_MAX if words else _PAGE_MAX):]
    answer = {"ok": True, "count": len(kept), "redaction_status": status,
              "next_before": rows[kept[0]]["id"] if len(kept) < len(found) else None}
    if not words:
        return {**answer, "messages": [{**rows[i], "text": rows[i]["text"][:_MESSAGE_CHARS]} for i in kept]}
    ends = [row["id"] for row in rows[1:]] + [None]
    return {**answer, "hits": [{**{key: rows[i][key] for key in ("id", "role", "timestamp")},
                                "snippet": _around(rows[i]["text"], words), "open_before": ends[i]}
                               for i in reversed(kept)]}


def chat_lines(db: Any, session_id: str) -> tuple[list[dict[str, Any]], str]:
    """Every message a person or an agent wrote in the chat, oldest first (``id``, ``role`` operator, agent or system,
    ``text``, ``timestamp``), and what the mask did: ``safe``, ``redacted`` or ``would_redact``. Raises when the store
    does not read."""

    rows, seen, verdicts = [], set(), set()
    for index, raw in enumerate(stored_messages(db, session_id)):
        role, words = _said(raw)
        # A compressed part can carry a message again, with more context around it: its first place counts.
        marks = {raw.get("message_uid"), raw.get("platform_message_id") and (role, raw["platform_message_id"], words)}
        if not words or (marks := marks - {None, ""}) & seen:
            continue
        seen |= marks
        # MUTATION: keep ``words`` as they are and test_a_thread_is_read_as_its_words shows the password.
        text, verdict = safe_display_body_text(words, fallback="Message hidden by redaction boundary", limit=None,
                                               masked=True)
        verdicts.add(verdict)
        rows.append({"id": safe_assignment_text(raw.get("message_uid") or raw.get("id"), limit=120) or str(index),
                     "role": role, "text": text, "timestamp": iso_timestamp(raw.get("created_at") or raw.get("timestamp"))})
    return rows, next((word for word in ("redacted", "would_redact") if word in verdicts), "safe")


def last_line(db: Any, session_id: str, *, tip: str, parts: int = 2) -> tuple[str, str, bool]:
    """``(text, verdict, stopped)``: the last words a person or an agent wrote in the chat (empty for none), what the
    mask did to them (:func:`chat_lines`), and whether the answer they belong to was stopped. Hermes' own account of
    where a stop landed is nobody's words. Reads the end of *tip*, the chat's part in
    use, and more only when nobody wrote there. ``parts=1``: it has no other part to look for."""

    from agent.agent_runtime_helpers_placeholders import hidden_interrupt_placeholder_row

    from agent_runtime.chat_turn import stopped_partial_reply

    # What upstream stores for a reply stopped before its first word: a hidden row with no words and this mark.
    unsaid = hidden_interrupt_placeholder_row()["api_content"]
    stopped = False
    for newest in _ENDS:
        for raw in reversed(stored_messages(db, session_id, newest=newest, tip=tip, lineage=parts > 1)):
            words = _said(raw)[1]
            if (raw.get("display_metadata") or {}).get("interrupted"):
                # MUTATION: keep the words and test_a_stopped_answer_is_a_fact_of_the_row previews the engine's.
                stopped, words = True, stopped_partial_reply({"final_response": words})
            # MUTATION: skip this and test_a_stopped_answer_is_a_fact_of_the_row's chat stopped unsaid says nothing of it.
            stopped = stopped or (raw.get("role") == "assistant" and raw.get("api_content") == unsaid)
            if words:
                return *safe_display_body_text(words, fallback="Message hidden by redaction boundary", limit=None,
                                               masked=True), stopped
    return "", "safe", stopped


def stored_messages(db: Any, session_id: str, *, newest: int | None = None,
                    tip: str | None = None, lineage: bool = True) -> list[dict[str, Any]]:
    """The chat's stored rows across its compressed parts, archived ones included, each as its own chat shows it;
    ``newest``: only that many from its end, the ones a compression made left out; ``tip``: its part in
    use, when the caller has it."""

    from agent_runtime.chat_media import shown_message
    from agent_runtime.chats import is_canonical_session_persistence
    from agent_runtime.upstream_doors import session_store
    from session_rules.turns import project_compaction_message_for_display

    if is_canonical_session_persistence(db):
        try:
            tip = tip or session_store(db).lineage.resolve_resume_target(session_id)
        except Exception:
            tip = session_id
        rows = transcript_rows(db, tip, TranscriptRead(view=TranscriptView.DISPLAY, include_lineage=lineage,
                                                      limit=newest, latest=newest is not None))
    else:
        rows = transcript_rows(db, session_id)
    # The model's summary of what a compression took out is nobody's message; a reply inside its row is.
    # MUTATION: keep the rows and test_a_thread_is_read_as_its_words shows the summary.
    rows = [row for raw in rows
            if (row := project_compaction_message_for_display(raw) if raw.get("_compressed_summary") else raw)]
    # MUTATION: return ``rows`` and a chat's history and its search show an attached file's text and path.
    return [shown_message(row) for row in rows]


def _said(raw: dict[str, Any]) -> tuple[str, str]:
    """``(role, words)`` of one stored row; no words for one nobody wrote: a tool's, a hidden or an empty one."""

    from agent_runtime.chat_turn import printable_reply_text
    from agent_runtime.chat_history.operator_envelopes import strip_operator_envelopes
    from agent_runtime.upstream_doors import RUNTIME_NOTE_ENVELOPE

    role, content, kind = raw.get("role"), raw.get("content"), raw.get("display_kind")
    if role not in ("user", "assistant") or kind == "hidden":
        return "", ""
    if role == "assistant":
        return "agent", printable_reply_text(_curate_chat_message_text("agent", content)).strip()
    shown = raw.get("display_metadata") or {}
    words = strip_operator_envelopes(content)[0].removeprefix(RUNTIME_NOTE_ENVELOPE)
    words = _curate_chat_message_text("operator", kind == "steer" and shown.get("display_text") or words)
    return "system" if shown.get("steering") and kind != "steer" else "operator", (words or "").strip()


def _around(text: str, words: list[str]) -> str:
    at = min(text.casefold().find(word) for word in words)
    start, end = max(0, at - _SNIPPET_CONTEXT), min(len(text), at + _SNIPPET_CONTEXT)
    return ("…" if start else "") + " ".join(text[start:end].split()) + ("…" if end < len(text) else "")


def _at_most(limit: Any, most: int) -> int:
    try:
        return max(1, min(most, int(limit or most)))
    except (TypeError, ValueError):
        return most


def _unread(kind: str, error: str) -> dict[str, Any]:
    return {"ok": False, "error_kind": kind, "error": error}
