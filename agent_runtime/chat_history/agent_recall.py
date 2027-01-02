"""Which saved chats an agent's own tools may read in the turn it is running: those the account it works for may open.

The asker is the chat the turn runs in, as the runtime hands it to the tool, never an argument of the call. A chat that
records an account reads as that account, under the one owner rule (``conversation_owner.owner_admits``). One that records
none is this computer's operator's and reads everything, unless somebody else started the turn: then it reads what no
account owns. A paired install's chat, one nobody stamped, a run beside a chat (``/bg``) and one a store that does not
open may hold read themselves alone, and are asked about themselves alone. So does a story, and no other chat reads it,
this computer's operator's neither. Every reader passes the one rule,
:meth:`RecallReader.admits`; of a chat that does not say whose it is, :meth:`RecallReader.reads` answers. A chat that may not be read is answered as one that does not exist, and is left out before
any limit is counted.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
import logging
import re
from types import SimpleNamespace
from typing import Any

from agent_runtime.chats import ChatNotFound, ChatRecord, chat_in, open_chat, open_chat_stores, row_metadata
from agent_runtime.chats import nobodys_id
from agent_runtime.chats import (
    UNSTAMPED, ConversationOwnerError, current_chat_principal, owner_admits, recorded_client_scope,
    session_client_scope)
from agent_runtime.upstream_doors import session_db_read_all
from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER

__layer__ = "stores"
logger = logging.getLogger(__name__)
__all__ = ["RecallReader", "agent_recall_store", "chat_in_lane", "recall_reader", "recall_scope"]


@dataclass(frozen=True, slots=True)
class RecallReader:
    """Who reads: the chat's root, and the account it acts for (``None``: the operator). ``unowned_only``: somebody
    else started a turn in an untagged chat. ``alone``: no chat but its own, its earlier and later compressed parts
    included, and no shared store."""

    root: str | None = None
    account: str | None = None
    unowned_only: bool = False
    alone: bool = False
    #: The chat's own account could not be read: its store did not open, or its owner record does not read.
    unread: bool = False
    #: Whose a thread this chat opens is, as ``create_chat`` stamps it: ``{}`` this computer's operator's, ``None``
    #: nobody says whose this chat is.
    thread_owner: dict[str, str] | None = field(default_factory=dict, compare=False)
    #: The part of the chat the turn runs in: a compressed branch's later parts are found from it, not from the root.
    part: str | None = field(default=None, compare=False)

    def admits(self, chat: ChatRecord, *, unreadable: bool = False) -> bool:
        """The one rule. *unreadable*: the answer for a chat whose owner record does not read."""

        if self.root is not None and chat.root["id"] == self.root:
            return True
        # MUTATION: leave the story out and test_a_story_and_the_other_chats_know_nothing_of_each_other reddens.
        if self.alone or _may_be_a_story(chat):
            return False
        try:
            owners = {session_client_scope(row) for row in (chat.root, chat.row)}
        except ConversationOwnerError:
            return unreadable
        # MUTATION: answer True here and every row of test_an_agent_reads_its_accounts_chats_alone reddens.
        return owners == {None} if self.unowned_only else all(owner_admits(owner, self.account) for owner in owners)

    def hears(self, chat: ChatRecord) -> bool:
        """Whether the answer to a request this chat made in *chat* may come back to it: also in a thread of the paired
        install it works for, which it reads no other way."""

        install = (self.thread_owner or {}).get("peer_install_id")
        return self.admits(chat) or install is not None and row_metadata(chat.root).get("peer_install_id") == install

    def reads(self, chats: Iterable[ChatRecord | None]) -> bool:
        """Whether this reader may read the chat that *chats* are, as each store asked holds it. This computer's
        operator reads one that does not say whose it is too: its owner record does not read, another profile took it
        over, or no store holds it yet."""

        # MUTATION: answer False here and test_the_operator_finds_a_chat_that_does_not_say_whose_it_is reddens.
        operator = self.account is None and not (self.unowned_only or self.alone)
        held = [chat for chat in chats if chat is not None]
        return any(self.admits(chat, unreadable=operator) for chat in held) if held else operator

    def readable(self, session_ids: Iterable[str | None]) -> frozenset[str]:
        """Those of *session_ids* this reader may read (:meth:`reads`)."""

        with open_chat_stores() as stores:
            return frozenset(item for item in {*session_ids} if item and self.reads(
                chat_in(db, item) for _, db in stores if db is not None))

    def may_be_told(self, session_ids: Iterable[str | None]) -> dict[str | None, bool]:
        """Those of *session_ids* this reader may hear of: True for one it may read, False for one no store here knows (a
        paired computer's, or a deleted one), which cannot be judged. A reader of itself alone, or of what no account owns,
        hears of none of those; nor does any while a store that may know it does not open."""

        ids = set(session_ids)
        with open_chat_stores() as stores:
            whole = not (self.alone or self.unowned_only) and all(db is not None for _, db in stores)
            held = {item: [chat for _, db in stores if item and db is not None and (chat := chat_in(db, item)) is not None]
                    for item in ids}
        return {item: bool(chats) for item, chats in held.items() if (self.reads(chats) if chats else whole)}


def recall_reader(session_id: str | None) -> RecallReader:
    """The reader a turn in chat *session_id* is, before any argument of the tool call is looked at."""

    from agent_runtime.chat_turn import turn_requester

    requester = turn_requester()
    # MUTATION: treat every requester as the operator and test_an_untagged_chat_somebody_else_drives reads an account's.
    outsider = requester is not None and requester.kind not in (CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER)
    if not session_id:
        return RecallReader(unowned_only=True)
    with open_chat_stores() as stores:
        unread = any(db is None for _, db in stores)
        chat = next((chat for _, db in stores if db is not None and (chat := chat_in(db, session_id)) is not None), None)
    if chat is None:  # a terminal chat is saved with its first message
        nobodys = nobodys_id(session_id)
        # MUTATION: leave ``unread`` out of ``alone`` and test_a_store_that_does_not_open_narrows_a_reader reddens.
        return RecallReader(session_id, unowned_only=outsider, alone=nobodys or unread, unread=unread,
                            thread_owner=None if nobodys else {})
    root = chat.root["id"]
    try:
        account = recorded_client_scope(chat.root) or getattr(current_chat_principal(), "client_scope", None)
    except ConversationOwnerError:
        return RecallReader(root, alone=True, unread=True, part=session_id)
    alone = "peer_install_id" in row_metadata(chat.root) or chat.root.get(UNSTAMPED) is True or _may_be_a_story(chat)
    return RecallReader(root, account, unowned_only=outsider and account is None, alone=alone,
                        thread_owner=_thread_owner(chat.root, account), part=session_id)


def _may_be_a_story(chat: ChatRecord) -> bool:
    """Whether *chat* is a story. One whose record does not read is taken for one when it names the fact; any other is
    judged as before, so what is no story stays found."""

    try:
        return chat.story
    except ValueError:
        return bool(re.search("""["']story["']""", f"{chat.root.get('model_config')}{chat.row.get('model_config')}"))


def _thread_owner(root: Mapping[str, Any], account: str | None) -> dict[str, str] | None:
    """The owner fact of chat *root* that a thread opened from it carries too: a paired install, an account, or the
    monitor of an Episode no account owns."""

    facts = row_metadata(root)
    if install := facts.get("peer_install_id"):
        return {"peer_install_id": str(install)}
    if session_client_scope(root) is None or recorded_client_scope(root):
        return {"client_scope": account} if account else {}
    # The operator's alone, and only a monitor says why.
    return {"lens_monitor_id": str(facts["lens_monitor_id"])} if facts.get("lens_monitor_id") else None


def chat_in_lane(session_id: str, *, handle: str, default_session: str | None, asker: str | None, peer: bool) -> bool:
    """Whether *session_id* is a chat of the agent instance *handle*, its default chat or one whose row names it, that
    chat *asker*'s turn may read. ``peer``: another install asks, which its own rule judges (``require_peer_owner``).
    Raises :class:`ChatNotFound` (``session_db_unavailable``) when it or the asker's own could not be read: nobody knows
    then whose it is."""

    try:
        with open_chat(session_id) as (chat, _):
            theirs = session_id == default_session or bool(handle) and chat.is_root and chat.instance_id == handle
            if peer or not theirs:
                return theirs
            reader = recall_reader(asker)
            # MUTATION: skip the reader and test_an_agent_reads_its_accounts_chats_alone opens the other's thread.
            if not (admitted := reader.admits(chat)) and reader.unread:
                raise ChatNotFound("session_db_unavailable")
            return admitted
    except ChatNotFound as exc:
        # MUTATION: answer here too and test_a_teammates_chat_that_does_not_open_is_said_so reddens.
        if exc.reason != "session_not_found":
            raise
        return session_id == default_session  # never used yet


_reader: ContextVar[RecallReader | None] = ContextVar("agent_recall_reader", default=None)


@contextmanager
def recall_scope(reader: RecallReader | None) -> Iterator[None]:
    """The agent tool call inside reads as *reader*; ``None`` for a store that is shared on purpose."""

    token = _reader.set(reader)
    try:
        yield
    finally:
        _reader.reset(token)


def agent_recall_store(store: Any) -> Any:
    """*store* as the agent tool call around this one may read it: the seam in ``tools/session_search_tool.py``. A call
    outside one is a person's or a test's own and reads *store* itself."""

    reader = _reader.get()
    if reader is None:
        return store
    return _RecallStore(store, reader)


#: SQLite's word for a record that is no JSON; the store's error class for it is that of a damaged file.
_NO_JSON = "malformed JSON"


def _recent(store: Any, query: Any) -> tuple[Any, ...]:
    """The store's recent chats, less any whose record does not read. Upstream's browse reads every candidate's record in
    one query, so one that is no JSON fails it for the whole store; its plain listing passes over the damage."""

    from persistence.core.errors import PermanentStoreError

    try:
        return store.sessions.list_recent_sessions(query)
    except PermanentStoreError as exc:
        # MUTATION: raise here always and test_a_chat_whose_record_does_not_read_leaves_the_others_to_browse reddens.
        if _NO_JSON not in str(exc):  # the store itself is damaged
            raise
        logger.warning("a chat's record does not read; the recent chats are listed without it")
    unread = {row["id"] for row in session_db_read_all(
        store, "SELECT id FROM sessions WHERE model_config IS NOT NULL AND NOT json_valid(model_config)", ())}
    kept = [row for row in _listed(store, query, limit=query.candidate_limit) if row.session_id not in unread]
    return tuple(sorted(kept, key=lambda row: row.last_active or row.started_at or 0, reverse=True)[:query.limit])


def _listed(store: Any, query: Any, *, limit: int | None, **only: Any) -> list[Any]:
    """Rows of the store's plain listing, in the shape its browse gives them."""

    from persistence.conversation.sessions import SessionQuery, SessionWindow

    listed = store.sessions.list_sessions(SessionQuery(exclude_sources=query.exclude_sources, **only),
                                          SessionWindow(limit=limit), compact_rows=True)
    return [SimpleNamespace(session_id=row.session.session_id, title=row.session.title, source=row.session.source,
                            started_at=row.session.started_at, last_active=row.last_active,
                            message_count=row.session.message_count, preview=row.preview) for row in listed]


class _RecallStore:
    """The reads ``session_search`` makes of a store, over the chats its reader may read. It offers those alone: a read
    upstream adds later fails here instead of answering unfiltered."""

    def __init__(self, store: Any, reader: RecallReader) -> None:
        view = _View(store, reader)
        self.sessions, self.search = _Sessions(view), _Search(view)
        self.messages, self.lineage = _Messages(view), _Lineage(view)


@dataclass(slots=True)
class _View:
    store: Any
    reader: RecallReader
    seen: dict[str, bool] = field(default_factory=dict)

    def admits(self, session_id: str | None) -> bool:
        if not session_id:
            return False
        if session_id not in self.seen:
            self.seen[session_id] = self.reader.reads([chat_in(self.store, session_id)])
        return self.seen[session_id]

    def itself(self) -> list[str] | None:
        """The chat's own parts for a reader that reads no other chat; ``None`` for any other reader."""

        if not self.reader.alone:
            return None
        root, lineage = self.reader.root, self.store.lineage
        # A branch's first part names itself alone as its lineage; the chain names what came after it.
        # MUTATION: ask the root's lineage alone and test_a_branch_compressed_twice_finds_its_middle_part reddens.
        return list({*lineage.lineage(self.reader.part or root), *lineage.chain(root)}) if root else []


@dataclass(slots=True)
class _Sessions:
    view: _View

    def get(self, session_id: str) -> Any:
        return self.view.store.sessions.get(session_id) if self.view.admits(session_id) else None

    def resolve_by_title(self, title: str) -> str | None:
        found = self.view.store.sessions.resolve_by_title(title)
        return found if self.view.admits(found) else None

    def list_recent_sessions(self, query: Any) -> list[Any]:
        """The newest ``query.limit`` readable rows: the store is asked for more until it has no more."""

        if self.view.reader.alone:
            return self._itself(query)
        wanted = asked = query.limit
        while True:
            rows = _recent(self.view.store, replace(query, limit=asked, candidate_limit=None, lineage_limit=None))
            kept = [row for row in rows if self.view.admits(row.session_id)]
            # MUTATION: return after the first round and test_another_accounts_chats_do_not_shorten_a_page reddens.
            if len(kept) >= wanted or len(rows) < asked or asked >= _BROWSE_MOST:
                return kept[:wanted]
            asked = min(asked * 4, _BROWSE_MOST)

    def _itself(self, query: Any) -> list[Any]:
        from persistence.conversation.sessions import SessionOrder

        root = self.view.reader.root
        rows = _listed(self.view.store, query, limit=None, id_query=root, order=SessionOrder.LAST_ACTIVE) if root else []
        return [row for row in rows if self.view.admits(row.session_id)][:query.limit]


#: As many recent chats as upstream's own browse ever weighs (``RECENT_BROWSE_CANDIDATE_CAP``).
_BROWSE_MOST = 2048


@dataclass(slots=True)
class _Search:
    view: _View

    def search_messages(self, *, limit: int, offset: int = 0, **query: Any) -> list[Any]:
        """The best *limit* readable hits after *offset*, however many of another account's lie between them."""

        if (itself := self.view.itself()) is not None and query.get("compacted_in_session") is None:
            # MUTATION: leave it out and test_a_chat_that_reads_only_itself_asks_inside_itself reddens.
            asked = query.get("session_ids")
            query["session_ids"] = itself if asked is None else [item for item in asked if item in itself]
        kept: list[Any] = []
        at, size = 0, max(limit + offset, 100)
        while len(kept) < limit + offset:
            page = self.view.store.search.search_messages(limit=size, offset=at, **query)
            kept += [hit for hit in page if self.view.admits(hit.session_id)]
            if len(page) < size:
                break
            at += size
        return kept[offset:offset + limit]

    def any_term_query(self, query: str) -> str | None:
        return self.view.store.search.any_term_query(query)

    def search_index_rebuild_status(self) -> Any:
        return self.view.store.search.search_index_rebuild_status()


@dataclass(slots=True)
class _Messages:
    view: _View

    def message_storage_state(self, message_id: Any) -> Any:
        state = self.view.store.messages.message_storage_state(message_id)
        return state if state is not None and self.view.admits(state.session_id) else None

    def read_transcript(self, session_id: str, *args: Any, **kwargs: Any) -> Any:
        return self._read("read_transcript", session_id, *args, **kwargs)

    def read_around(self, session_id: str, *args: Any, **kwargs: Any) -> Any:
        return self._read("read_around", session_id, *args, **kwargs)

    def read_anchored_view(self, session_id: str, *args: Any, **kwargs: Any) -> Any:
        return self._read("read_anchored_view", session_id, *args, **kwargs)

    def _read(self, name: str, session_id: str, *args: Any, **kwargs: Any) -> Any:
        if not self.view.admits(session_id):
            raise LookupError("session_not_found")
        return getattr(self.view.store.messages, name)(session_id, *args, **kwargs)


@dataclass(slots=True)
class _Lineage:
    view: _View

    def lineage(self, session_id: str) -> tuple[str, ...]:
        return tuple(item for item in self.view.store.lineage.lineage(session_id) if self.view.admits(item))
