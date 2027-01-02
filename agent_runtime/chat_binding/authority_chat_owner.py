"""Whose chat a chat made on upstream's session authority is: its agent and its account, stamped once when it is made
and read back through the one owner rule (``conversation_owner``).

``session.create`` takes neither, so whoever made the chat stamps it at once, in the authority's own process
(``plugin.eternia-harness.chat_owner.stamp``): Eternia for its own chats with its signed-in account, the serve's relay
for a paired device's with the account the pairing bound, never one the device sent. The stamp is the four keys an
agent's chat has always carried in ``model_config`` (:data:`STAMP_KEYS`). A chat nobody stamped is no account's
and runs no turn (``ChatRecord.unstamped``); a branch, a reset or a compressed continuation is its origin's
(``continuation_owner``). A branch outlives its origin, so its client stamps it too, with the facts it already reads as
its own, and the stamp writes what every continuation keeps (``kept_facts``)
and holds it to its origin's limits.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agent_runtime.chat_binding.chat_list_moves import announce_chat_list_move, recorded_chat
from agent_runtime.chat_binding.whose_chat import agent_read, readable_profile_chats
from agent_runtime.chats import chat_in, row_metadata
from agent_runtime.chats import (
    UNSTAMPED, ConversationOwnerError, client_scope as account_digest, kept_facts, origin_is_gone, owner_admits, require_session_owner,
    session_client_scope)
from agent_runtime.chats import owner_row

__layer__ = "lanes"
__all__ = ["STAMP_KEYS", "archived_chats_rpc", "readable_chats_rpc", "stamp_chat_owner",
           "account_reaches_helper"]

logger = logging.getLogger(__name__)

STAMP_KEYS = ("client_scope", "mission_chat_root_id", "persona_id", "persona_instance_id")


def stamp_chat_owner(params: dict[str, Any], *, session_id: str | None,
                     agent: tuple[str, str] | None,
                     take_limits: Callable[..., None] | None = None) -> dict[str, Any]:
    """RPC ``chat_owner.stamp {session_id, persona_instance_id, client_scope, title?, lens_monitor_id?, peer_install_id?,
    channel_source?, channel_key?, channel_sender?, asked_by?}`` -> the stamp. Only a chat with no
    message and no owner takes one, or a branch its origin's own; the same stamp again answers it; any other is refused.
    ``agent``: the ``(persona id, instance id)`` the asked instance is in this profile (``agents.profile_agent``).
    ``take_limits``: ``chat_settings.take_limits_along``, which comes after this feature; a caller that stamps no branch
    gives none."""

    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.store import chat_root_config_lock
    from agent_runtime.upstream_doors import is_messaging_app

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
        if branch and take_limits is not None:
            # MUTATION: leave it out and test_a_branch_of_upstreams_is_limited_once's branch has every tool.
            try:
                take_limits(persona_id, session_id, origins=_origins(db, config))
            except OSError:
                # Every chat is on Look only while they do not read. Not written, so its first turn asks for them again.
                # MUTATION: go on and test_a_branch_stamped_while_the_limits_do_not_read_gets_them_after is wide then.
                logger.warning("the limits of branch %s could not be taken along", session_id, exc_info=True)
                return {"session_id": session_id, **stamp}
        # MUTATION: leave these out and test_chat_begin's stamped branch of a story is none.
        kept = kept_facts(settled)  # once stamped it no longer asks its origin
        # MUTATION: leave it out and test_a_chat_after_a_deleted_one_is_stamped_a_story remembers as any other.
        # Nobody can tell what it was, and from now on its own record is believed. A messaging app's chat is left as it is: a
        # story begins in Eternia, and this would take an ordinary chat's memory without a word. The accepted gap: a story
        # handed to an app and deleted after /new there, before the next message, goes on as an ordinary, empty chat.
        if origin_is_gone(db, row) and not is_messaging_app(row.get("source")):
            kept["story"] = True
        db.sessions.patch_model_config(
            session_id, {key: value for key, value in {**stamp, **origin, **kept}.items() if value})
        _title_chat(db, row, params.get("title"))
        chat = recorded_chat(chat_in(db, session_id))
    if chat is not None:
        # MUTATION: tell nobody and another window lists a new chat only when somebody writes in it.
        announce_chat_list_move(session_id=str(session_id), persona_instance_id=instance_id, persona_id=persona_id,
                                change_kind="created", client_scope=chat[2])
    return {"session_id": session_id, **stamp}


def _origins(db: Any, config: Mapping[str, Any]) -> list[str]:
    """The chats a branch came from, nearest first, up to the first that answers for itself. Limits are kept by a
    chat's first row, and upstream branches from its last."""

    found: list[str] = []
    while (origin := config.get("_branched_from")) and not config.get("persona_instance_id"):
        chat = chat_in(db, origin)
        root = str(chat.root["id"]) if chat is not None else origin
        if root in found:
            break
        found.append(root)
        stored = db.sessions.get(root)
        config = (stored.model_config or {}) if stored is not None else {}
    return found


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
    from agent_runtime.chats import chat_store_reader

    scope = named_account(params)
    limit, cursor = params.get("limit", 200), params.get("cursor")
    if type(limit) is not int or not 1 <= limit <= 200 or not (cursor is None or str(cursor).isdecimal()):
        raise ValueError("chat_owner.archived takes limit 1-200 and the cursor it answered")
    home, start = _profile_home(), int(cursor or 0)
    query = SessionQuery(archived_only=True, exclude_sources=INTERNAL_LISTING_SOURCES, order=SessionOrder.LAST_ACTIVE)
    with chat_store_reader(home) as db:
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


def account_reaches_helper(home: Path, helper: str, *, client_scope: str | None,
                           reads_agent: Callable[[str], bool] | None = None) -> bool:
    """Whether the account may see or act on a delegated helper of the profile at ``home``: THE rule for every
    ``subagent.*`` verb and a helper's ``session.transcript``. ``helper`` is its ``subagent_id`` or its own session id.
    A helper is its parent chat's, so the chat at the top of its delegations decides, under the one owner rule. False
    for no account, for an id that names no helper and for one whose parent is gone or does not read: a caller answers
    all of them as a helper that does not exist."""

    from agent.subagents.sessions import SUBAGENT_ID_KEY
    from agent_runtime.chats import chat_store_reader

    if not helper or not client_scope:
        return False
    with chat_store_reader(home) as db:
        parents = [_parent_chat(db, item) for item in db.sessions.subagent_session_ids(helper, SUBAGENT_ID_KEY) or [helper]]
        try:
            # MUTATION: answer True and test_a_helper_is_its_parent_chats_accounts' other account reaches the helper.
            return all(row is not None and owner_admits(owner := session_client_scope(row), client_scope)
                       and agent_read(row, owner, reads_agent) for row in parents)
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
