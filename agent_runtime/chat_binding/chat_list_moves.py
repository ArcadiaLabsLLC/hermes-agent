"""A listed chat's move, written once on the event log, from whichever process made it.

A new chat (``created``, the mint: ``persona_chat_durability.ensure_persona_chat_session``) and a chat archived,
unarchived, renamed or auto-titled (the saved-chat verbs, the turn's automatic title) each append one
``persona_chat.metadata_updated`` here (:func:`announce_chat_list_move`); a delete appends one
``persona_chat.deleted`` (:func:`announce_chat_deleted`). The serve's ``serve.list_changes`` follows the log and
tells the subscribed connections, so a chat moved by the command line is heard like one moved by Eternia (rows
RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED,
RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH).

Upstream's ``hermes sessions rename`` / ``delete`` write a saved session without knowing it is an agent's chat; their
fork lines ask :func:`announce_stored_chat_renamed` / :func:`stored_chat_delete_notice`, which read the row (before a
delete: its owner is gone after it) and announce only a listed chat whose owner reads. An owner that does not read
is never announced: an owner-less notice would reach every account.

At the stores layer, beside the mint that calls it.
"""

from __future__ import annotations

from agent_runtime.chats import owner_row

import logging
from collections.abc import Callable, Collection
from typing import Any

__layer__ = "stores"

__all__ = ["CHAT_LIST_MOVES", "announce_chat_deleted", "announce_chat_list_move", "announce_listed_chat",
           "announce_saved_chat_move",
           "announce_stored_chat_renamed", "listed_chat_owner", "recorded_chat", "stored_chat_delete_notice"]

#: ``persona_chat.metadata_updated``'s ``change_kind`` -> the ``change`` word the chats list push says.
#: ``created`` is the mint; ``auto_title_updated`` is the turn's automatic title (``chat_turn_commit.settle``); the
#: rest are the saved-chat verbs (``chat_verbs.archive``, ``chat_verbs.rename``) and ``hermes sessions rename``;
#: ``moved`` is a move onto another copy of its agent (``persona_chat_move``);
#: ``standing_rule_changed`` is a set or clear of the chat's standing rule (``chat_standing_rule``).
#: ``scene_changed`` and ``setup_changed`` are a set or clear of its scene and its setup.
#: ``permission_changed`` is every write of the chat's permission (``chat_tools.tool_permissions``), a reply's too.
#: ``tools_changed``: the chat got or lost its own Chrome (``chat_tools.chat_chrome``).
#: A delete is ``persona_chat.deleted``.
CHAT_LIST_MOVES = {"created": "created", "archived": "archived", "unarchived": "unarchived", "renamed": "renamed",
                   "auto_title_updated": "titled", "standing_rule_changed": "standing_rule_changed", "moved": "moved",
                   "scene_changed": "scene_changed", "setup_changed": "setup_changed",
                   "permission_changed": "permission_changed", "tools_changed": "tools_changed"}


def announce_chat_list_move(*, session_id: str, persona_instance_id: str | None, persona_id: str | None,
                            change_kind: str, client_scope: str | None) -> bool:
    """Append the one ``persona_chat.metadata_updated`` a listed chat's move writes, carrying the chat's
    recorded owner (``client_scope``, ``None`` for an untagged chat) so the push reaches only its readers.
    Fail-safe: the move already landed; a lost notice leaves the list until its next read."""

    payload: dict[str, Any] = {"persona_instance_id": persona_instance_id, "root_chat_session_id": session_id,
                               "change_kind": change_kind}
    if client_scope is not None:
        payload["client_scope"] = client_scope
    return _append_chat_event("persona_chat.metadata_updated", session_id, persona_id, payload, change_kind)


def announce_chat_deleted(*, session_id: str, persona_instance_id: str | None, persona_id: str | None,
                          client_scope: str | None, **detail: Any) -> bool:
    """Append the one ``persona_chat.deleted`` a removed chat writes, its owner carried as in
    :func:`announce_chat_list_move`; *detail* rides along (``requested_by``)."""

    payload: dict[str, Any] = {"session_id": session_id, "deleted_session": True, **detail}
    if persona_instance_id:
        payload["persona_instance_id"] = persona_instance_id
    if client_scope is not None:
        payload["client_scope"] = client_scope
    return _append_chat_event("persona_chat.deleted", session_id, persona_id, payload, "deleted")


def _append_chat_event(event_type: str, session_id: str, persona_id: str | None, payload: dict[str, Any],
                       change: str) -> bool:
    from hermes_time import now

    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    try:
        EventLog().append(Event(type=event_type, task_id=None, run_id=None, persona_id=persona_id or None, ts=now(),
                                payload=payload, session_id=session_id))
    except Exception:  # health: allow BLE001 -- the move landed; its notice is best effort
        logging.getLogger(__name__).warning("chat list move %s of %s not announced", change, session_id,
                                            exc_info=True)
        return False
    return True


def _listed_chat(session_db: Any, session_id: str) -> tuple[str, str | None, str | None] | None:
    """``(persona_instance_id, persona_id, owner)`` of a saved session that is a listed agent chat whose owner reads
    (``None`` for an untagged chat), else ``None``. *session_db* answers ``get_session`` with the stored row."""

    from agent_runtime.chats import ConversationOwnerError, session_client_scope
    from agent_runtime.chats import persona_chat_session_owner, stored_model_config

    if not (instance_id := persona_chat_session_owner(session_db, session_id)):
        return None
    try:
        owner = session_client_scope(owner_row(session_db, session_id))
    except ConversationOwnerError:
        return None
    persona_id = stored_model_config(session_db, session_id).get("persona_id")
    return instance_id, persona_id if isinstance(persona_id, str) else None, owner


def recorded_chat(chat: Any) -> tuple[str, str | None, str | None] | None:
    """:func:`_listed_chat` of an opened chat (``chat_record.ChatRecord``), whichever engine made it."""

    from agent_runtime.chats import row_metadata
    from agent_runtime.chats import ConversationOwnerError, session_client_scope

    if chat is None or not chat.instance_id:
        return None
    try:
        owner = session_client_scope(chat.root)
    except ConversationOwnerError:
        return None
    return chat.instance_id, row_metadata(chat.root).get("persona_id"), owner


def listed_chat_owner(session_id: str) -> tuple[str, str | None] | None:
    """``(persona_instance_id, owner)`` of a saved session that is a listed agent chat whose owner reads
    (``None`` for an untagged chat), read off the store the chat lives in (its agent's own profile store for a
    placed agent, the conversation scope its writers and the chat list open), opened READ; else ``None`` (not a
    listed chat, an owner that does not read, or no store). A chat made on the session owner names no agent in its
    id, so every profile's store is asked for it."""

    from agent_runtime.chat_binding.chat_heads import resolve_conversation_chat_scope
    from agent_runtime.chats import ChatNotFound, open_chat
    from agent_runtime.chats import chat_session_db_read_scope

    scope = resolve_conversation_chat_scope(session_id=session_id)
    with chat_session_db_read_scope(scope) as opened:
        chat = None if opened is None else _listed_chat(opened, session_id)
    if chat is None:
        try:
            # MUTATION: look only where the id says and no turn of a chat made on the session owner is ever told.
            with open_chat(session_id) as (record, _):
                chat = recorded_chat(record)
        except ChatNotFound:
            return None
    return None if chat is None else (chat[0], chat[2])


def announce_listed_chat(session_id: str, persona_id: str, change_kind: str) -> bool:
    """Announce *change_kind* for the chat when it is a listed one whose owner reads, whichever store has it."""

    try:
        chat = listed_chat_owner(session_id)
    except Exception:  # health: allow BLE001 -- the change landed; its notice is best effort
        logging.getLogger(__name__).warning("the reader of chat %s was not found", session_id, exc_info=True)
        return False
    return chat is not None and announce_chat_list_move(
        session_id=session_id, persona_instance_id=chat[0], persona_id=persona_id, change_kind=change_kind,
        client_scope=chat[1])


def announce_saved_chat_move(session_db: Any, session_id: str, change_kind: str) -> bool:
    """Announce *change_kind* for a saved session when it is a listed chat whose owner reads; False otherwise."""

    if (chat := _listed_chat(session_db, session_id)) is None:
        return False
    instance_id, persona_id, owner = chat
    return announce_chat_list_move(session_id=session_id, persona_instance_id=instance_id, persona_id=persona_id,
                                   change_kind=change_kind, client_scope=owner)


def announce_stored_chat_renamed(store: Any, session_id: str) -> bool:
    """``hermes sessions rename``'s notice, after the title is written: ``renamed`` for a listed chat."""

    # MUTATION: return False here and test_a_chat_renamed_from_the_command_line_is_heard_as_renamed reddens.
    return announce_saved_chat_move(store, session_id, "renamed")


def stored_chat_delete_notice(store: Any, session_id: str) -> Callable[[Collection[str]], bool]:
    """``hermes sessions delete``'s notice, read BEFORE the delete (the row and its owner are gone after it): a call
    taking the ids the delete removed, announcing ``deleted`` when *session_id* is among them and was a listed chat."""

    chat = _listed_chat(store, session_id)

    def heard(removed: Collection[str]) -> bool:
        # MUTATION: return False here and test_a_chat_deleted_from_the_command_line_is_heard_as_deleted reddens.
        if chat is None or session_id not in removed:
            return False
        instance_id, persona_id, owner = chat
        return announce_chat_deleted(session_id=session_id, persona_instance_id=instance_id, persona_id=persona_id,
                                     client_scope=owner, requested_by="cli")

    return heard
