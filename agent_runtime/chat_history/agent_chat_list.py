"""An agent's saved chats as the agent tools and a paired install's roster show them: rows of the one chat list
(``instance_history``), which reads every store and both engines' chats, for whoever asks (``agent_recall``)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_history.agent_recall import RecallReader
from agent_runtime.chats import ChatNotFound, open_chat, row_metadata
from agent_runtime.chat_history.instance_history import read_instance_chats
from agent_runtime.chat_history.history_rows import chat_history_row

__layer__ = "lanes"
__all__ = ["agent_chat_rows", "saved_chat_rows"]

#: The least chats read at a time: most of a page can be other accounts' chats, which the asker's list leaves out.
_PAGE = 50


def agent_chat_rows(instance_id: str, *, limit: int, default_chat: str | None = None,
                    reader: RecallReader | None = None) -> list[dict[str, Any]]:
    """The agent's *limit* most recently used chats, its default one first, then the running ones; those *reader*
    may read (None: all).
    Raises ``InstanceHistoryRefused`` when the chats cannot be read."""

    rows: dict[str, dict[str, Any]] = {}
    position = None
    while True:
        page, position = read_instance_chats(instance_id, limit=max(limit, _PAGE), before=position)
        readable = frozenset(row["session_id"] for row in page)
        if reader is not None:
            readable = reader.readable(readable)
        # MUTATION: keep every row and test_an_agent_reads_its_accounts_chats_alone's session list names the other's.
        rows |= {row["session_id"]: row for row in page if row["session_id"] in readable}
        # MUTATION: stop at the first page and test_another_accounts_chats_do_not_shorten_a_page reddens.
        if len(rows) >= limit or position is None:
            break
    if default_chat and default_chat not in rows:
        rows |= saved_chat_rows({default_chat: instance_id}, reader=reader)
    ranked = sorted(rows.values(), key=lambda row: str(row.get("updated_at") or ""), reverse=True)
    # MUTATION: leave out the running ones and test_an_old_chat_that_runs_is_listed_for_its_own_account_alone misses it.
    ranked.sort(key=lambda row: (row["session_id"] != default_chat, row["runtime_state"] != "busy"))
    return ranked[:limit]


def saved_chat_rows(chats: Mapping[str | None, str], *, reader: RecallReader | None = None) -> dict[str, dict[str, Any]]:
    """``{chat id: its row}``, titles and counts only, of the saved chats *reader* may read. *chats* names each one's
    agent: the one whose default chat it is."""

    rows = {}
    for session_id, instance_id in chats.items():
        if not session_id:
            continue
        try:
            with open_chat(session_id) as (chat, db):
                if reader is None or reader.admits(chat):
                    rows[session_id] = chat_history_row(
                        dict(chat.row), persona_id=row_metadata(chat.root).get("persona_id"), instance_id=instance_id,
                        session_id=session_id, session_db=db, last_words=False)
        except ChatNotFound:  # none yet, or in a store that does not read: the agent is listed without it
            continue
    return rows
