"""The saved chats' messages that declare media, newest first, read from every chat store: the media scope's source.

A user row is read as its chat shows it (``chat_media.shown_message`` turns what either engine stored for a picture
into ``MEDIA:`` lines); an agent row as stored. A row of a kind (a notice, a steer) and a summary are nobody's message
and declare nothing. Never raises: a head that cannot be read adds nothing.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_media import DECLARATION_ADMITS, shown_message
from agent_runtime.chats import agent_chat_sql, chat_in, open_chat_stores
from agent_runtime.chat_history.operator_envelopes import strip_operator_envelopes
from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.upstream_doors import session_db_read_all

__layer__ = "stores"
__all__ = ["chat_media_messages"]

_MARKS = (*DECLARATION_ADMITS, "[Image attached", "@image:")
_SQL = (
    "SELECT m.timestamp, m.id, m.session_id, m.role, m.content FROM messages m JOIN sessions s ON s.id = m.session_id "
    f"WHERE {agent_chat_sql('s', continuations=True)} AND (m.role = 'assistant' OR m.role = 'user' AND ?) "
    # MUTATION: drop these and a notice's row, or a steer somebody else wrote, declares the picture its text names.
    "AND (m.role = 'assistant' OR m.display_kind IS NULL) AND COALESCE(m._compressed_summary, 0) = 0 AND ("
    + " OR ".join("instr(m.content, ?) > 0" for _ in _MARKS)
    + ") ORDER BY m.timestamp DESC, m.id DESC LIMIT ?"
)


def chat_media_messages(*, limit: int, persons: bool = True) -> tuple[list[tuple[str, str]], bool]:
    """``([(session_id, text), ...], truncated)``: at most ``limit`` declaring messages, newest first; ``persons``:
    those a person wrote too, which another device reads by name and so has no reference to join on."""

    rows: list[Any] = []
    truncated = False
    try:
        with open_chat_stores() as stores:
            for _, db in stores:
                if db is not None:
                    page = session_db_read_all(db, _SQL, [persons, *_MARKS, limit + 1])
                    agents = {sid for sid in {row[2] for row in page} if _an_agents(db, sid)}
                    rows.extend(row for row in page if row[2] in agents)
                    truncated = truncated or len(page) > limit
    except Exception:
        return [], False
    rows.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [(str(row[2]), _text(row[3], row[4])) for row in rows[:limit]], truncated or len(rows) > limit


def _an_agents(db: Any, session_id: str) -> bool:
    """Whether the session is an agent's chat or a later part of one, by the chat it continues."""
    chat = chat_in(db, session_id)
    return chat is not None and (chat.instance_id is not None or chat.row.get("source") == PERSONA_CHAT_SESSION_SOURCE)


def _text(role: str, content: Any) -> str:
    if role != "user":
        return str(content or "")
    return strip_operator_envelopes(shown_message({"role": role, "content": content})["content"])[0]
