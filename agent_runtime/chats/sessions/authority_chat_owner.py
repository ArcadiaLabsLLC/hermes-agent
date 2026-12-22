"""Whose chat a chat made on upstream's session authority is: its agent and its account, stamped once when it is made
and read back through the one owner rule (``conversation_owner``).

``session.create`` takes neither, so whoever made the chat stamps it at once, in the authority's own process
(``plugin.eternia-harness.chat_owner.stamp``): Eternia for its own chats with its signed-in account, the serve's relay
for a paired device's with the account the pairing bound, never one the device sent. The stamp is the four keys an
agent's chat has always carried in ``model_config`` (:data:`STAMP_KEYS`). A chat nobody stamped is no account's and runs no turn (:func:`unstamped_chat`); a branch, a
reset or a compressed continuation is its origin's (``continuation_owner``) and takes no stamp of its own.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions.chat_owners import readable_chat_ids
from agent_runtime.chats.sessions.conversation_owner import (
    UNSTAMPED, ConversationOwnerError, client_scope as account_digest, require_session_owner, session_client_scope)
from agent_runtime.chats.sessions.episode_marks import owner_row

__layer__ = "lanes"
__all__ = ["STAMP_KEYS", "readable_chats_rpc", "readable_profile_chats", "stamp_chat_owner", "unstamped_chat"]
__all__ = ["STAMP_KEYS", "archived_chats_rpc", "readable_chats_rpc", "readable_profile_chats", "stamp_chat_owner"]

STAMP_KEYS = ("client_scope", "mission_chat_root_id", "persona_id", "persona_instance_id")


def stamp_chat_owner(params: dict[str, Any], *, session_id: str | None,
                     agent: tuple[str, str] | None) -> dict[str, Any]:
    """RPC ``chat_owner.stamp {session_id, persona_instance_id, client_scope}`` -> the stamp. Only a chat with no
    message and no owner takes one; the same stamp again answers it; any other is refused. ``agent``: the
    ``(persona id, instance id)`` the asked instance is in this profile (``agents.profile_agent``)."""

    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.store import chat_root_config_lock

    scope, home = _named_account(params), _profile_home()
    if agent is None:  # unknown, or another profile's agent, which has no chat here
        raise ConversationOwnerError("persona_instance_not_found")
    persona_id, instance_id = agent
    stamp = {"client_scope": scope, "mission_chat_root_id": session_id, "persona_id": persona_id,
             "persona_instance_id": instance_id}
    with open_persistence(profile_scope(home=home)) as db, chat_root_config_lock(str(session_id or "")):
        row = owner_row(db, session_id) if session_id else None
        if row is None:
            raise ConversationOwnerError("session_not_found")
        # MUTATION: skip this call and test_authority_chat_owner's other account takes the chat.
        if row.get(UNSTAMPED) is not True:
            require_session_owner(row, scope)
        config = db.sessions.get(session_id).model_config
        held = {key: config.get(key) for key in STAMP_KEYS}
        if held == stamp:
            return {"session_id": session_id, **stamp}
        # Using an untagged chat never tags it (``require_session_owner``): only a new one is stamped.
        # MUTATION: drop this and test_authority_chat_owner's used chat is taken by whoever stamps it.
        if any(held.values()) or row.get("message_count") or (
                row.get(UNSTAMPED) is not True and session_client_scope(row)):
            raise ConversationOwnerError("conversation_owner_changed")
        db.sessions.patch_model_config(session_id, {key: value for key, value in stamp.items() if value})
    return {"session_id": session_id, **stamp}


def readable_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.readable {session_ids, client_scope}`` -> ``{session_ids}``: those of this profile's chats the
    account may read, for a list upstream answers unfiltered (``session.list``)."""

    ids = params.get("session_ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ValueError("chat_owner.readable names the chats it asks about: session_ids")
    readable = readable_profile_chats(_profile_home(), ids, client_scope=_named_account(params))
    return {"session_ids": [item for item in ids if item in readable]}


def archived_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.archived {client_scope, limit?, cursor?}`` -> ``{sessions, next_cursor}``: this profile's
    chats a person archived that the account may read, latest activity first. ``client_scope`` is always named; null
    is signed out. The idle sweep's own archive, hidden rows and internal sources (``tool``) are not chats here."""

    from persistence.conversation.sessions import INTERNAL_LISTING_SOURCES, SessionOrder, SessionQuery, SessionWindow
    from persistence_assembly import open_persistence_reader

    scope = _named_account(params)
    limit, cursor = params.get("limit", 200), params.get("cursor")
    if type(limit) is not int or not 1 <= limit <= 200 or not (cursor is None or str(cursor).isdecimal()):
        raise ValueError("chat_owner.archived takes limit 1-200 and the cursor it answered")
    home, start = _profile_home(), int(cursor or 0)
    query = SessionQuery(archived_only=True, exclude_sources=INTERNAL_LISTING_SOURCES, order=SessionOrder.LAST_ACTIVE)
    with open_persistence_reader(home) as db:
        entries = [entry for entry in db.sessions.list_sessions(query, SessionWindow(limit=None), compact_rows=True)
                   if not (entry.session.hidden or entry.session.auto_archived)]
    # MUTATION: page before this filter and a page is short of the rows another account hides.
    readable = readable_profile_chats(home, [entry.session.session_id for entry in entries], client_scope=scope)
    rows = [{"session_id": entry.session.session_id, "title": entry.session.title or "",
             "preview": entry.preview or None, "message_count": entry.session.message_count,
             "started_at": entry.session.started_at, "last_active_at": entry.last_active}
            for entry in entries if entry.session.session_id in readable]
    end = start + limit
    return {"sessions": rows[start:end], "next_cursor": str(end) if end < len(rows) else None}


def readable_profile_chats(home: Path, session_ids: Iterable[str], *, client_scope: str | None) -> frozenset[str]:
    """The chats of the profile at ``home`` that ``client_scope`` may read under the one owner rule: its account's and
    the untagged ones, never a Lens Episode's, a paired install's or one whose row does not read. A continuation
    is judged with the chat it continues, so one that lost its stamp is no more open than its root."""

    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        roots = {item: next(iter(db.lineage.lineage(item)), item) for item in {*session_ids} if item}
        readable = readable_chat_ids({*roots, *roots.values()}, client_scope=client_scope, session_db=db)
    return frozenset(item for item, root in roots.items() if item in readable and root in readable)


def unstamped_chat(session_id: str) -> bool:
    """Whether ``session_id``, a chat of the profile this process runs a turn in, records no agent and no account
    though it was made on the session authority. One with no row is unstamped too: nothing says whose it is."""

    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(_profile_home()) as db:
        row = owner_row(db, session_id)
    return row is None or row.get(UNSTAMPED) is True


def _named_account(params: dict[str, Any]) -> str | None:
    """``client_scope``, always sent: null says signed out, so a forgotten account is an error, not a public chat."""

    # MUTATION: read ``params.get`` and test_a_new_chat_is_stamped_once's call without an account passes.
    if "client_scope" not in params:
        raise ConversationOwnerError("client_scope_required")
    return account_digest(params["client_scope"])


def _profile_home() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home())
