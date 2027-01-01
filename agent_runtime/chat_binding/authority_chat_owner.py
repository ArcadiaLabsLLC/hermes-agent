"""Whose chat a chat made on upstream's session authority is: its agent and its account, stamped once when it is made
and read back through the one owner rule (``conversation_owner``).

``session.create`` takes neither, so whoever made the chat stamps it at once, in the authority's own process
(``plugin.eternia-harness.chat_owner.stamp``): Eternia for its own chats with its signed-in account, the serve's relay
for a paired device's with the account the pairing bound, never one the device sent. The stamp is the four keys an
agent's chat has always carried in ``model_config`` (:data:`STAMP_KEYS`). A chat nobody stamped is no account's
and runs no turn (``ChatRecord.unstamped``); a branch, a reset or a compressed continuation is its origin's
(``continuation_owner``). A branch outlives its origin, so its client stamps it too, with the facts it already reads as
its own.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from agent_runtime.chat_binding.chat_list_moves import announce_chat_list_move, recorded_chat
from agent_runtime.chats import chat_holder, chat_in, row_metadata
from agent_runtime.chats import (
    UNSTAMPED, ConversationOwnerError, client_scope as account_digest, owner_admits, require_session_owner,
    session_client_scope)
from agent_runtime.chats import owner_row
from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.vocabulary import PERSONA_CHAT_SCRATCH_SOURCE

__layer__ = "lanes"
__all__ = ["STAMP_KEYS", "archived_chats_rpc", "readable_chats_rpc", "readable_profile_chats", "stamp_chat_owner",
           "account_reaches_helper"]

STAMP_KEYS = ("client_scope", "mission_chat_root_id", "persona_id", "persona_instance_id")
#: A delegated helper's rows and an agent run's scratch ones carry its agent but are no chat of the person's.
_HELPER_SOURCES = frozenset({"subagent", PERSONA_CHAT_SCRATCH_SOURCE})


def stamp_chat_owner(params: dict[str, Any], *, session_id: str | None,
                     agent: tuple[str, str] | None) -> dict[str, Any]:
    """RPC ``chat_owner.stamp {session_id, persona_instance_id, client_scope, title?, lens_monitor_id?, peer_install_id?,
    channel_source?, channel_key?, channel_sender?, asked_by?}`` -> the stamp. Only a chat with no
    message and no owner takes one, or a branch its origin's own; the same stamp again answers it; any other is refused.
    ``agent``: the ``(persona id, instance id)`` the asked instance is in this profile (``agents.profile_agent``)."""

    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.store import chat_root_config_lock

    scope, home = named_account(params), _profile_home()
    if agent is None:  # unknown, or another profile's agent, which has no chat here
        raise ConversationOwnerError("persona_instance_not_found")
    persona_id, instance_id = agent
    stamp = {"client_scope": scope, "mission_chat_root_id": session_id, "persona_id": persona_id,
             "persona_instance_id": instance_id}
    for key in ("lens_monitor_id", "peer_install_id"):  # with no account: the operator's alone, that install's alone
        if params.get(key) is not None:
            stamp[key] = str(params[key])
    # Where an external gateway's conversation came from, as its rows have always said: a fact, not whose chat it is.
    origin = {key: str(params[key]) for key in ("channel_source", "channel_key", "channel_sender") if params.get(key)}
    # {session_id, persona_instance_id}: the agent's chat that asked for this one; half of it names nobody.
    asked = params.get("asked_by") or {}
    asked = {key: str(asked[key]) for key in ("session_id", "persona_instance_id") if asked.get(key)}
    if len(asked) == 2:
        origin["_dispatched_from"] = asked
    with open_persistence(profile_scope(home=home)) as db, chat_root_config_lock(str(session_id or "")):
        row = owner_row(db, session_id) if session_id else None
        if row is None:
            raise ConversationOwnerError("session_not_found")
        # MUTATION: skip this call and test_authority_chat_owner's other account takes the chat.
        if row.get(UNSTAMPED) is not True:
            require_session_owner(row, scope)
        config = db.sessions.get(session_id).model_config
        held = {key: config.get(key) for key in {**dict.fromkeys(STAMP_KEYS), **stamp}}
        if held == stamp:
            _title_chat(db, row, params.get("title"))
            return {"session_id": session_id, **stamp}
        settled = row_metadata(row)
        branch = bool(config.get("_branched_from")) and {key: settled.get(key) for key in held} == stamp
        # Using an untagged chat never tags it (``require_session_owner``): only a new one is stamped.
        # MUTATION: drop this and test_authority_chat_owner's used chat is taken by whoever stamps it.
        # One begun with /new says only which chat was before it, whose account was asked for above.
        if not branch and (any(held.values()) or row.get("message_count") or (
                not config.get("_reset_from") and row.get(UNSTAMPED) is not True and session_client_scope(row))):
            raise ConversationOwnerError("conversation_owner_changed")
        db.sessions.patch_model_config(session_id, {key: value for key, value in {**stamp, **origin}.items() if value})
        _title_chat(db, row, params.get("title"))
        chat = recorded_chat(chat_in(db, session_id))
    if chat is not None:
        # MUTATION: tell nobody and another window lists a new chat only when somebody writes in it.
        announce_chat_list_move(session_id=str(session_id), persona_instance_id=instance_id, persona_id=persona_id,
                                change_kind="created", client_scope=chat[2])
    return {"session_id": session_id, **stamp}


def _title_chat(db: Any, row: Mapping[str, Any], title: Any) -> None:
    """Name the chat; a title is one chat's alone, so a second chat of the same work is told apart by its id."""

    if not title or row.get("title"):
        return
    title = str(title)[:80]
    try:
        db.sessions.set_title(row["id"], title)
    except ValueError:
        db.sessions.set_title(row["id"], f"{title} · {row['id'][-8:]}")


def readable_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.readable {session_ids, client_scope}`` -> ``{session_ids}``: those of this profile's chats the
    account may read, for a list upstream answers unfiltered (``session.list``)."""

    ids = params.get("session_ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ValueError("chat_owner.readable names the chats it asks about: session_ids")
    readable = readable_profile_chats(_profile_home(), ids, client_scope=named_account(params))
    return {"session_ids": [item for item in ids if item in readable]}


def archived_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.archived {client_scope, limit?, cursor?}`` -> ``{sessions, next_cursor}``: this profile's
    chats a person archived that the account may read, latest activity first. ``client_scope`` is always named; null
    is signed out. The idle sweep's own archive, hidden rows and internal sources (``tool``) are not chats here."""

    from persistence.conversation.sessions import INTERNAL_LISTING_SOURCES, SessionOrder, SessionQuery, SessionWindow
    from persistence_assembly import open_persistence_reader

    scope = named_account(params)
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
    # MUTATION: name ``session.session_id`` and test_authority_compressed_chat's archived chat is unknown to the list.
    rows = [{"session_id": entry.lineage_root_id or entry.session.session_id, "title": entry.session.title or "",
             "preview": entry.preview or None, "message_count": entry.session.message_count,
             "started_at": entry.session.started_at, "last_active_at": entry.last_active}
            for entry in entries if entry.session.session_id in readable]
    end = start + limit
    return {"sessions": rows[start:end], "next_cursor": str(end) if end < len(rows) else None}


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

    with open_persistence_reader(home) as db:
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
        return listed and _agent_read(row, owner, reads_agent)
    except ConversationOwnerError:
        return False


def _agent_read(row: dict[str, Any], owner: str | None, reads_agent: Callable[[str], bool] | None) -> bool:
    """A chat that records its account is that account's; one that records none follows its agent."""
    agent = None if owner is not None or reads_agent is None else chat_holder(row)
    return agent is None or reads_agent(agent)


def account_reaches_helper(home: Path, helper: str, *, client_scope: str | None,
                           reads_agent: Callable[[str], bool] | None = None) -> bool:
    """Whether the account may see or act on a delegated helper of the profile at ``home``: THE rule for every
    ``subagent.*`` verb and a helper's ``session.transcript``. ``helper`` is its ``subagent_id`` or its own session id.
    A helper is its parent chat's, so the chat at the top of its delegations decides, under the one owner rule. False
    for no account, for an id that names no helper and for one whose parent is gone or does not read: a caller answers
    all of them as a helper that does not exist."""

    from agent.subagents.sessions import SUBAGENT_ID_KEY
    from persistence_assembly import open_persistence_reader

    if not helper or not client_scope:
        return False
    with open_persistence_reader(home) as db:
        parents = [_parent_chat(db, item) for item in db.sessions.subagent_session_ids(helper, SUBAGENT_ID_KEY) or [helper]]
        try:
            # MUTATION: answer True and test_a_helper_is_its_parent_chats_accounts' other account reaches the helper.
            return all(row is not None and owner_admits(owner := session_client_scope(row), client_scope)
                       and _agent_read(row, owner, reads_agent) for row in parents)
        except ConversationOwnerError:
            return False


def _parent_chat(db: Any, session_id: str) -> dict[str, Any] | None:
    """The owner row of the chat a helper's session was delegated from, through helpers of helpers; None when
    ``session_id`` is no helper's or a parent is gone."""

    row, seen = owner_row(db, session_id), {session_id}
    while row is not None and (parent := row_metadata(row).get("_delegate_from")):
        if parent in seen:
            return None
        seen.add(parent)
        row = owner_row(db, parent)
    # MUTATION: return the helper's own row and the test's unstamped parent lends its helper to every account.
    return row if len(seen) > 1 else None


def named_account(params: dict[str, Any]) -> str | None:
    """``client_scope``, always sent: null says signed out, so a forgotten account is an error, not a public chat."""

    # MUTATION: read ``params.get`` and test_a_new_chat_is_stamped_once's call without an account passes.
    if "client_scope" not in params:
        raise ConversationOwnerError("client_scope_required")
    return account_digest(params["client_scope"])


def _profile_home() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home())
