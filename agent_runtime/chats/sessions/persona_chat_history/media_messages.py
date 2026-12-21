"""The saved chats' messages that declare media, newest first, read from every chat head: the media scope's source.

A user row is read as the history shows it (:func:`strip_operator_envelopes` turns its stored image notes
into ``MEDIA:`` lines); an agent row as stored. Never raises: a head that cannot be read adds nothing.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_media import DECLARATION_ADMITS
from agent_runtime.chats.sessions import chat_heads, chat_session_db
from agent_runtime.chats.sessions.persona_chat_history.operator_envelopes import strip_operator_envelopes
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.upstream_doors import session_db_read_all

__layer__ = "stores"
__all__ = ["chat_media_messages"]

_MARKS = (*DECLARATION_ADMITS, "[Image attached")
_SQL = (
    "SELECT m.timestamp, m.id, m.session_id, m.role, m.content FROM messages m JOIN sessions s ON s.id = m.session_id "
    "WHERE s.source = ? AND m.role IN ('user', 'assistant') AND ("
    + " OR ".join("instr(m.content, ?) > 0" for _ in _MARKS)
    + ") ORDER BY m.timestamp DESC, m.id DESC LIMIT ?"
)


def chat_media_messages(*, limit: int, instances: Any) -> tuple[list[tuple[str, str]], bool]:
    """``([(session_id, text), ...], truncated)``: at most ``limit`` declaring messages, newest first.

    ``instances`` is the agent roster, whose per-profile heads are read beside the process head."""

    rows: list[Any] = []
    try:
        with chat_session_db.chat_session_db_read_scope() as process:
            with chat_heads.holder_read_heads(instances, retired=chat_heads.RetiredHolders(),
                                              process_db=process) as heads:
                sources = {id(read.db): read.db for read in heads.values() if read.db is not None}
                for db in ([process] if process is not None else []) + list(sources.values()):
                    rows.extend(session_db_read_all(db, _SQL, [PERSONA_CHAT_SESSION_SOURCE, *_MARKS, limit + 1]))
    except Exception:
        return [], False
    rows.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [(str(row[2]), _text(row[3], row[4])) for row in rows[:limit]], len(rows) > limit


def _text(role: str, content: Any) -> str:
    return strip_operator_envelopes(content)[0] if role == "user" else str(content or "")
