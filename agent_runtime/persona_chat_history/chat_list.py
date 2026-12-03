"""The chat list as Eternia reads it: the recent chats, live ones pinned, titles only.

One builder for both readers: the snapshot frame's ``persona_chat_history``
(``SnapshotFrameBuild.persona_chat``) and ``runtime.persona.chat.list``
(``serve_rpc/reads.py``), so the call and the frame never answer two chat lists
(RT-PKG-ETERNIA-LISTS-AN-AGENTS-CHATS-WITH-ONE-CALL). Each row keeps its recency
anchors and ``clarify_token`` (the chat's waiting question's token, or ``None``);
the transcript is dropped and flagged ``messages_evicted``. One agent's whole,
paged chat list is ``runtime.operator.conversation.list``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from ..models import PersonaInstance
from .summary import persona_chat_frame_history
from .vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL

__layer__ = "lanes"

__all__ = [
    "chat_list_rows",
    "chat_list_session_db",
    "read_persona_chat_list",
    "without_inline_messages",
]


def without_inline_messages(row: dict) -> dict:
    """Mark the omitted transcript on a copy, retaining the session's own metadata."""
    return {**row, "messages": [], "messages_evicted": True}


def chat_list_rows(rows: list) -> list:
    """The chat-list rows: recency pointers only.

    Keeps every recency pointer (session id + last-message anchors + counts +
    timestamps) but drops the heavy ``messages`` tail, flagging each row so a
    consumer distinguishes an evicted tail from a genuinely empty chat. The tail
    is fetched per chat with ``runtime.persona.chat.history``."""

    return [without_inline_messages(row) if isinstance(row, dict) else row for row in rows]


@contextmanager
def chat_list_session_db(session_db: Any | None = None) -> Iterator[Any | None]:
    """*session_db* when given; else the chat store opened READ, closed on the way out (``None`` when absent)."""

    if session_db is not None:
        yield session_db
        return
    from ..chat_session_scope import SessionDbAccess, open_chat_session_db

    opened = open_chat_session_db(access=SessionDbAccess.READ)
    try:
        yield opened
    finally:
        if opened is not None:
            try:
                opened.close()
            except Exception:  # a read must not fail on release
                pass


def read_persona_chat_list(
    *,
    persona_instance_id: str | None = None,
    persona_instances: Iterable[PersonaInstance] | None = None,
    session_db: Any | None = None,
) -> list[dict[str, Any]]:
    """The chat list read on its own: the rows the frame's ``persona_chat_history`` carries, in its order.

    *persona_instance_id* narrows to that agent's rows of the same list (the
    frame's bound is kept, so a row here is the frame's row byte for byte).
    *persona_instances* defaults to the roster the frame offers.
    """

    if persona_instances is None:
        from ..persona_assignments.roster import offered_persona_instances

        persona_instances = offered_persona_instances()
    with chat_list_session_db(session_db) as db:
        rows = chat_list_rows(
            persona_chat_frame_history(
                persona_instances=list(persona_instances),
                session_db=db,
                message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
            )
        )
    if persona_instance_id is None:
        return rows
    # MUTATION: return ``rows`` here and test_one_agents_chat_list_is_its_rows_of_the_frames_list reddens.
    return [row for row in rows if isinstance(row, dict) and row.get("persona_instance_id") == persona_instance_id]
