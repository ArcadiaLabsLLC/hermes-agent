"""The chat list as Eternia reads it: the recent chats, live ones pinned, titles only.

One builder for both readers: the snapshot frame's ``persona_chat_history``
(``SnapshotFrameBuild.persona_chat``) and ``runtime.persona.chat.list``
(``serve_rpc/reads.py``), so the call and the frame never answer two chat lists
(RT-PKG-ETERNIA-LISTS-AN-AGENTS-CHATS-WITH-ONE-CALL). The frame's rows keep their
recency anchors and ``clarify_token`` (the chat's waiting question's token, or
``None``), the transcript dropped and flagged ``messages_evicted``; the call answers
the lean list row (:func:`chat_list_row`) of the same row. One chat's turns are
``runtime.persona.chat.history``; one agent's whole, paged chat list is
``runtime.operator.conversation.list``. One chat found by its id alone, with the agent and
workspace it belongs to, is :func:`read_persona_chat` (``runtime.persona.chat.get``).

A move of a listed chat (created, archived, unarchived, renamed, auto-titled) is announced once on the event log
by ``chat_list_moves.announce_chat_list_move``; the serve's ``serve.list_changes`` follows the log and tells the
subscribed connections.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from agent_runtime.chats.sessions.conversation_owner import owner_admits
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.chats.sessions.persona_chat_history.summary import persona_chat_frame_history
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL

__layer__ = "lanes"

__all__ = [
    "CHAT_LIST_FIELDS",
    "UNSCOPED_RECENT_CHATS",
    "chat_list_row",
    "chat_list_rows",
    "chat_list_session_db",
    "read_chat_list_row",
    "read_persona_chat",
    "read_persona_chat_list",
    "readable_chat_ids",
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
    from agent_runtime.chats.sessions.chat_session_db import SessionDbAccess, open_chat_session_db

    opened = open_chat_session_db(access=SessionDbAccess.READ)
    try:
        yield opened
    finally:
        if opened is not None:
            try:
                opened.close()
            except Exception:  # a read must not fail on release
                pass


#: The fields a chat list row shows; the rest of the frame's row is the chat's own reads
#: (``runtime.persona.chat.history``). ``clarify_token`` is the waiting-for-your-answer flag:
#: the chat's waiting question's token, or ``None``. ``holder_retired`` says the agent copy that held
#: the chat was retired (the frame row's flag, ``summary.HistorySummary``): opening it moves it onto a
#: live copy. Whether a remembered chat is still stored is that chat's own read
#: (``runtime.operator.conversation.read`` answers ``session_not_found``), never a list flag.
CHAT_LIST_FIELDS = ("session_id", "persona_instance_id", "title", "state", "updated_at", "clarify_token",
                    "holder_retired")

#: How many chats an unscoped ``runtime.persona.chat.list`` answers: the most recently
#: active, across agents (owner 2026-12-03: "i'd add the recent 5 ids because it's like a
#: random pull i don't know what im doing request, since you'd hone in by workspace").
UNSCOPED_RECENT_CHATS = 5


def chat_list_row(row: dict) -> dict:
    """One lean chat-list row: :data:`CHAT_LIST_FIELDS` off the frame's own row."""

    lean = {key: row.get(key) for key in CHAT_LIST_FIELDS}
    # The frame sets the flag only on a retired holder's row; the list answers it either way.
    # MUTATION: answer False here and test_chat_owner_reach's retired-holder row reddens.
    lean["holder_retired"] = lean["holder_retired"] is True
    return lean


def read_persona_chat_list(
    *,
    persona_instance_id: str | None = None,
    persona_instances: Iterable[PersonaInstance] | None = None,
    session_db: Any | None = None,
    client_scope: str | None = None,
) -> list[dict[str, Any]]:
    """The chat list one screen shows: lean rows (:func:`chat_list_row`), newest first.

    With *persona_instance_id*: that agent's chats under the frame's own bound
    (``persona_chat_frame_history``: its recent chats, every live one pinned),
    built for that agent alone, so an agent outside the frame's global top chats
    still lists its own. Without: the :data:`UNSCOPED_RECENT_CHATS` most recently
    active of the frame's chats, never every chat. Each row's fields are the
    frame row's for that chat (one builder). *persona_instances* defaults to the
    roster the frame offers; the full roster always goes in, because attribution
    needs it (``persona_chat_history_summary``'s ``only_instance_ids``).

    With *client_scope* (the account a paired device acts as): only the chats the one owner rule
    (``conversation_owner.owner_admits``) opens to it, its account's and the untagged ones, left out
    before the unscoped cut, so the five are five of its own (row
    ``RT-PKG-A-PAIRED-DEVICES-CHAT-AND-AGENT-LISTS-SHOW-ONLY-ITS-ACCOUNTS-CHATS``).
    """

    if persona_instances is None:
        from agent_runtime.agents import offered_persona_instances

        persona_instances = offered_persona_instances()
    # MUTATION: pass no ``only_instance_ids`` and test_one_agents_chat_list_is_its_own_chats reddens.
    narrow = {"only_instance_ids": frozenset({persona_instance_id})} if persona_instance_id is not None else {}
    with chat_list_session_db(session_db) as db:
        rows = [
            row
            for row in persona_chat_frame_history(
                persona_instances=list(persona_instances),
                session_db=db,
                message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
                **narrow,
            )
            # MUTATION: drop the owner_admits arm and test_a_device_lists_none_of_another_accounts_chats reddens.
            if isinstance(row, dict) and owner_admits(row.get("client_scope"), client_scope)
        ]
    rows.sort(key=lambda row: (str(row.get("updated_at") or ""), str(row.get("session_id") or "")), reverse=True)
    if persona_instance_id is None:
        # MUTATION: keep every row here and test_an_unscoped_chat_list_is_the_five_newest reddens.
        rows = rows[:UNSCOPED_RECENT_CHATS]
    return [chat_list_row(row) for row in rows]


def read_persona_chat(
    session_id: str,
    *,
    persona_instances: Iterable[PersonaInstance] | None = None,
    session_db: Any | None = None,
    client_scope: str | None = None,
) -> dict[str, Any] | None:
    """One chat by its id alone: its lean list row (:func:`chat_list_row`, the frame's own row for it)
    plus the ``persona_id`` and ``workspace_id`` it belongs to, so a client opens it without paging
    the chat list (row ``RT-PKG-ETERNIA-FINDS-A-CHATS-AGENT-FROM-ITS-CHAT-ID-ALONE``).

    ``None`` when no chat has that id, or when *client_scope* (the account a paired device acts as) may
    not open it under the one owner rule (``conversation_owner.owner_admits``): both answer alike, so a
    device learns nothing of another account's chats, as the list leaves them out. ``workspace_id`` is
    the holding agent's placement, ``None`` for a retired holder or an unplaced one."""

    found = _one_chat(session_id, persona_instances=persona_instances, session_db=session_db,
                      client_scope=client_scope)
    if found is None:
        return None
    row, instances = found
    holder = next((instance for instance in instances if instance.id == row.get("persona_instance_id")), None)
    return {**chat_list_row(row), "persona_id": row.get("persona_id"),
            "workspace_id": getattr(holder, "workspace_id", None)}


def read_chat_list_row(session_id: str, *, client_scope: str | None = None,
                       session_db: Any | None = None) -> dict[str, Any] | None:
    """One chat's row exactly as ``runtime.persona.chat.list`` shows it (:func:`chat_list_row`), or ``None``
    when no chat has that id or *client_scope* may not read it (the list's own owner rule). A chat create
    answers with it, so Eternia places the new chat without re-reading the list (row
    RT-PKG-A-CHAT-CREATE-AND-DELETE-ANSWER-WITH-THE-CHATS-LIST-ROW)."""

    found = _one_chat(session_id, persona_instances=None, session_db=session_db, client_scope=client_scope)
    return None if found is None else chat_list_row(found[0])


def _one_chat(session_id: str, *, persona_instances: Iterable[PersonaInstance] | None, session_db: Any | None,
              client_scope: str | None) -> tuple[dict[str, Any], list[PersonaInstance]] | None:
    """The frame's row for *session_id* and the roster it was attributed against, when *client_scope* may read it."""

    if persona_instances is None:
        from agent_runtime.agents import offered_persona_instances

        persona_instances = offered_persona_instances()
    instances = list(persona_instances)
    with chat_list_session_db(session_db) as db:
        # MUTATION: pin nothing here and test_a_chat_is_found_by_its_id_alone's old chat is not found.
        rows = persona_chat_frame_history(
            persona_instances=instances, session_db=db, message_tail=DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
            also_pinned=frozenset({session_id}), only_session_ids=frozenset({session_id}))
    row = next((row for row in rows if isinstance(row, dict) and row.get("session_id") == session_id), None)
    # MUTATION: drop the owner_admits arm and test_a_chat_is_found_by_its_id_alone's other-account read answers its row.
    if row is None or not owner_admits(row.get("client_scope"), client_scope):
        return None
    return row, instances


def readable_chat_ids(session_ids: Iterable[str | None], *, client_scope: str | None,
                      session_db: Any | None = None) -> frozenset[str]:
    """The chats among *session_ids* that *client_scope* may read under the one owner rule
    (``conversation_owner.owner_admits``): every one for an unscoped caller; for a scoped one its
    account's and the untagged ones. A chat whose stored row is missing or whose owner does not read
    is left out, so a scoped caller never learns an id it could not open."""

    from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, session_client_scope

    wanted = frozenset(session_id for session_id in session_ids if session_id)
    if client_scope is None or not wanted:
        return wanted
    readable = set()
    with chat_list_session_db(session_db) as db:
        if db is None:
            return frozenset()
        for session_id in wanted:
            row = db.get_session(session_id)
            try:
                owner = session_client_scope(row) if row else None
            except ConversationOwnerError:
                continue
            # MUTATION: drop the owner_admits arm and test_the_agent_list_says_role_profile_and_loaded_chat reddens.
            if row and owner_admits(owner, client_scope):
                readable.add(session_id)
    return frozenset(readable)
