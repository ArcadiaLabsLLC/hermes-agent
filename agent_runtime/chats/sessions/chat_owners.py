"""Which of a set of chats an account may read, by each chat's recorded owner."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import nullcontext
from typing import Any

from agent_runtime.chats.sessions.chat_record import chat_in, open_chat_stores
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError

__layer__ = "stores"

__all__ = ["readable_chat_ids"]


def readable_chat_ids(session_ids: Iterable[str | None], *, client_scope: str | None,
                      session_db: Any | None = None) -> frozenset[str]:
    """The chats among *session_ids* that *client_scope* may read under the one owner rule
    (``chat_record.ChatRecord.require_owner``): every one for an unscoped caller; for a scoped one its
    account's and the untagged ones. A chat whose stored row is missing or whose owner does not read
    is left out, so a scoped caller never learns an id it could not open. *session_db* is the store
    that holds them; absent, every chat store is read."""

    wanted = frozenset(session_id for session_id in session_ids if session_id)
    if client_scope is None:
        return wanted
    if not wanted:
        return wanted
    with (open_chat_stores() if session_db is None else nullcontext([(None, session_db)])) as stores:
        return frozenset(session_id for session_id in wanted if any(
            _readable(db, session_id, client_scope) for _, db in stores if db is not None))


def _readable(db: Any, session_id: str, client_scope: str) -> bool:
    try:
        if (chat := chat_in(db, session_id)) is None:
            return False
        # MUTATION: skip this call and test_the_agent_list_says_role_profile_and_loaded_chat reddens.
        chat.require_owner(client_scope)
        return True
    except ConversationOwnerError:
        return False
