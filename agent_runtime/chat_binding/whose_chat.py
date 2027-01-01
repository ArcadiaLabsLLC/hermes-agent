"""Whose chat is this: the one place a person's press and the chat lists ask, and one step in an Insights recording.

:func:`require_its_own` is asked before Allow, Deny, Stop, a message, an undo and whatever else Eternia sends about a chat
(``acting_account``), :func:`readable_profile_chats` by the lists. Both judge by the one owner rule of ``chats``
(``conversation_owner``), from what the store says now: a chat's account is settled after the chat is made, also by
another program, so an answer is never kept.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
import logging
from pathlib import Path
from typing import Any

from agent_runtime.chats import (
    PERSONA_CHAT_SESSION_SOURCE, ConversationOwnerError, chat_holder, chat_in, open_chat, owner_admits, owner_row, row_metadata,
    session_client_scope)
from agent_runtime.observability import work_step
from agent_runtime.vocabulary import PERSONA_CHAT_SCRATCH_SOURCE

__layer__ = "lanes"
__all__ = ["agent_read", "readable_profile_chats", "require_its_own"]

logger = logging.getLogger(__name__)

#: Its name in a recording.
STEP = "whose chat is this"
#: A delegated helper's rows and an agent run's scratch ones carry its agent but are no chat of the person's.
_HELPER_SOURCES = frozenset({"subagent", PERSONA_CHAT_SCRATCH_SOURCE})


async def require_its_own(session_id: str, account: str, *, made: bool = False, home: Path | None = None,
                          authority: Any = None) -> None:
    """Refuse (``ConversationOwnerError``) a chat that is not the account's. ``made``: by the connection that asks, so
    nobody's until it stamps the chat or takes it back. ``authority``: the one the request goes to, whose store is open;
    ``home``: that profile's, looked in first when every store is asked."""
    # Opening the stores on a thread kept Allow, Deny and Stop waiting while other chats worked.
    if authority is None or not _says_yes(authority, session_id, account, made=made):
        await asyncio.to_thread(_in_full, session_id, account, made=made, home=home)


def _says_yes(authority: Any, session_id: str, account: str, *, made: bool) -> bool:
    """What the authority's open store says. Only a yes counts: a no, a chat it does not hold, and a store that is busy,
    replaced or unreadable are asked in full."""
    from agent_runtime.upstream_doors import session_store_replaced
    from gateway.session_persistence import authority_persistence

    try:
        store = authority_persistence(authority)
        with work_step(STEP), store.messages.read_snapshot() as seen:
            # Without a free reader the reads below would wait, here on the loop.
            if not seen.pinned or session_store_replaced(store) or (chat := chat_in(store, session_id)) is None:
                return False
            _hold_to(chat, account, made=made)
            return True
    except Exception:
        logger.debug("whose chat %s is was not read from the open store", session_id, exc_info=True)
        return False


def _in_full(session_id: str, account: str, *, made: bool = False, home: Path | None = None) -> None:
    try:
        with work_step(STEP), open_chat(session_id, likely_home=home) as (chat, _db):
            _hold_to(chat, account, made=made)
    except ConversationOwnerError:
        raise
    except Exception as unread:
        # The owner's own word for a chat that is gone. A store that does not read names no owner, so nothing passes.
        if getattr(unread, "reason", None) == "session_not_found":
            raise ConversationOwnerError("not_found") from unread
        logger.warning("whose chat %s is could not be read", session_id, exc_info=True)
        raise ConversationOwnerError("conversation_owner_unreadable") from unread


def _hold_to(chat: Any, account: str, *, made: bool) -> None:
    # MUTATION: ask ``unstamped`` alone and test_a_connection_that_names_its_account opens a chat another just made.
    if not (made and chat.unstamped):
        chat.require_owner(account)


def readable_profile_chats(home: Path, session_ids: Iterable[str], *, client_scope: str | None,
                           reads_agent: Callable[[str], bool] | None = None) -> frozenset[str]:
    """The chats of the profile at ``home`` that ``client_scope`` may read, as today's account chat list shows them:
    an agent's chats alone (an external gateway's among them), never a terminal's, a schedule's, a helper's or a
    scratch one; then the one owner rule: its account's and the untagged ones, never a Lens Episode's, a paired
    install's or one whose row does not read. None is a person signed out, who is shown only the chats that record no
    account: what a list shows, not a security boundary (whoever asks holds this computer's own access, and
    ``owner_admits`` reads None as its operator). A continuation is judged with the chat it continues. ``reads_agent``:
    for a paired account, whether it reads the agent of a chat that records no account."""

    from persistence_assembly import open_persistence_reader

    with work_step(STEP), open_persistence_reader(home) as db:
        roots = {item: next(iter(db.lineage.lineage(item)), item) for item in {*session_ids} if item}
        open_ = {item for item in {*roots, *roots.values()} if _account_chat_listed(
            owner_row(db, item), client_scope, reads_agent)}
    return frozenset(item for item, root in roots.items() if item in open_ and root in open_)


def _account_chat_listed(row: dict[str, Any] | None, scope: str | None,
                         reads_agent: Callable[[str], bool] | None = None) -> bool:
    if row is None:
        return False
    source, config = row.get("source"), row_metadata(row)
    # MUTATION: answer True for any source and test_a_new_chat_is_stamped_once's terminal chat is listed.
    if source != PERSONA_CHAT_SESSION_SOURCE and (source in _HELPER_SOURCES or not config.get("persona_instance_id")):
        return False
    try:
        owner = session_client_scope(row)
        # MUTATION: ask owner_admits alone and test_a_new_chat_is_stamped_once lists an account's chat signed out.
        listed = owner is None if scope is None else owner_admits(owner, scope)
        return listed and agent_read(row, owner, reads_agent)
    except ConversationOwnerError:
        return False


def agent_read(row: dict[str, Any], owner: str | None, reads_agent: Callable[[str], bool] | None) -> bool:
    """A chat that records its account is that account's; one that records none follows its agent."""
    agent = None if owner is not None or reads_agent is None else chat_holder(row)
    return agent is None or reads_agent(agent)
