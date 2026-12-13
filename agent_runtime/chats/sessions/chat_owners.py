"""Which of a set of chats an account may read, by each chat's recorded owner (one session-store read)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, owner_admits, session_client_scope

__layer__ = "stores"

__all__ = ["readable_chat_ids"]


def readable_chat_ids(session_ids: Iterable[str | None], *, client_scope: str | None,
                      session_db: Any | None = None) -> frozenset[str]:
    """The chats among *session_ids* that *client_scope* may read under the one owner rule
    (``conversation_owner.owner_admits``): every one for an unscoped caller; for a scoped one its
    account's and the untagged ones. A chat whose stored row is missing or whose owner does not read
    is left out, so a scoped caller never learns an id it could not open. *session_db* answers
    ``get_session``; absent, the chat store is opened READ for the call."""

    wanted = frozenset(session_id for session_id in session_ids if session_id)
    if client_scope is None or not wanted:
        return wanted
    if session_db is not None:
        return _readable(session_db, wanted, client_scope)
    from agent_runtime.chats.sessions.chat_session_db import SessionDbAccess, open_chat_session_db

    opened = open_chat_session_db(access=SessionDbAccess.READ)
    if opened is None:
        return frozenset()
    try:
        return _readable(opened, wanted, client_scope)
    finally:
        opened.close()


def _readable(session_db: Any, wanted: frozenset[str], client_scope: str) -> frozenset[str]:
    readable = set()
    for session_id in wanted:
        row = session_db.get_session(session_id)
        try:
            owner = session_client_scope(row) if row else None
        except ConversationOwnerError:
            continue
        # MUTATION: drop the owner_admits arm and test_the_agent_list_says_role_profile_and_loaded_chat reddens.
        if row and owner_admits(owner, client_scope):
            readable.add(session_id)
    return frozenset(readable)
