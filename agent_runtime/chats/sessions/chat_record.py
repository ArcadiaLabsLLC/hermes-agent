"""Which agent, account and store a saved chat belongs to, found by its session id: the one reader every kept chat
verb asks, for a chat made on upstream's session authority and for one the fork minted alike.

A chat lives in the ``state.db`` of the profile its agent runs in; one from before that lives in the chat head's. The
chat's own row names its agent and account (``authority_chat_owner.STAMP_KEYS``). A row the fork minted is read as it
stands: its source label makes it a chat, and one with no stamp is its minted id's agent's (:func:`recorded_chat_holder`).
A continuation is judged with the chat it continues, so one that lost its stamp is no more open than its root.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.chats.sessions.chat_scope_model import ChatHeadSource, ChatSessionScope, same_path, without_path
from agent_runtime.chats.sessions.continuation_owner import TERMINAL_SOURCES, kept_facts
from agent_runtime.chats.sessions.conversation_owner import (
    UNSTAMPED, ConversationOwnerError, current_chat_principal, recorded_client_scope, require_session_owner)
from agent_runtime.chats.sessions.episode_marks import owner_row
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.vocabulary import (
    canonical_persona_instance_id, chat_session_owner_instance_id, safe_assignment_text, safe_assignment_token,
)
from persistence.conversation.sessions import END_REASON_ADOPTED

__layer__ = "stores"

__all__ = [
    "ChatNotFound",
    "ChatRecord",
    "account_reads_chat",
    "agent_chat_sql",
    "asking_agent",
    "chat_agent",
    "chat_holder",
    "chat_in",
    "chat_store_home",
    "is_story",
    "keep_what_it_goes_on_from",
    "open_chat",
    "open_chat_stores",
    "open_chat_writer",
    "profile_at",
    "recorded_chat_holder",
    "row_metadata",
]


class ChatNotFound(LookupError):
    """No store holds the chat (``session_not_found``), or one that may could not be read (``session_db_unavailable``)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


#: A root's mark that ``old_chats`` settled an old engine's chat for the session owner: a model or a hide chosen
#: since is the person's own.
SETTLED_MARK = "old_engine_settled"


@dataclass(frozen=True, slots=True)
class ChatRecord:
    """A saved chat: the store it is in, its row, the row of the chat it continues (itself for a root) and the agent
    that holds it (``None`` when no agent is recorded)."""

    session_id: str
    scope: ChatSessionScope | None
    row: Mapping[str, Any]
    root: Mapping[str, Any]
    instance_id: str | None

    @property
    def is_root(self) -> bool:
        return self.root["id"] == self.session_id

    @property
    def settled(self) -> bool:
        """Whether the chat is an old engine's, settled for the session owner (``old_chats``)."""
        return bool(row_metadata(self.root).get(SETTLED_MARK))

    @property
    def from_an_app(self) -> bool:
        """Whether somebody opened the chat by writing to the agent's own bot on a messaging app."""
        from agent_runtime.upstream_doors import is_messaging_app

        return is_messaging_app(self.root.get("source"))

    @property
    def unstamped(self) -> bool:
        """Whether the chat records no agent and no account though it was made on the session owner."""
        return self.row.get(UNSTAMPED) is True

    @property
    def story(self) -> bool:
        """Whether the chat is a story. Its own record says so, each continuation's too (``KEPT_BY_CONTINUATIONS``), so one
        whose record says nothing is none, also when the chat it went on from is gone. Raises ``ValueError`` when its record
        does not read.

        The accepted gap: a story's branch whose own record was not written, as the owner stopped between making it and
        writing it (``owner_chat_moves``), counts as none once that story is deleted."""

        said = [_says_story(row) for row in (self.root, self.row)]
        return any(said)

    def require_owner(self, client_scope: str | None) -> str | None:
        """The account that owns the chat, or the one owner rule's ``ConversationOwnerError``. A chat that records none
        follows its agent for a paired caller (``ChatPrincipal.agent_reach``)."""
        for row in (self.root, self.row):
            require_session_owner(row, client_scope)
        owner = recorded_client_scope(self.root)
        if client_scope is not None and (reason := refused_for_its_agent(owner, self.instance_id)):
            raise ConversationOwnerError(reason)
        return owner


def _says_story(row: Mapping[str, Any]) -> bool:
    raw = row.get("model_config") or {}
    config = json.loads(raw) if isinstance(raw, str) else raw
    story = config.get("story", False) if isinstance(config, Mapping) else None
    if not isinstance(story, bool):
        raise ValueError("whether this chat is a story does not read")
    return story


def refused_for_its_agent(owner: str | None, instance_id: str | None) -> str | None:
    """Why this request's paired account does not reach a chat that records no account, by its agent; ``None`` where it
    does, where the chat records one and where the request is no paired account's."""
    asker = current_chat_principal()
    if owner is not None or not instance_id or asker is None or asker.agent_reach is None:
        return None
    return asker.agent_reach.refuses(instance_id)


def row_metadata(row: Mapping[str, Any]) -> dict[str, Any]:
    """The row's metadata, with what the owner check settled into it; empty when it does not read."""

    raw = row.get("model_config") or {}
    try:
        config = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return dict(config) if isinstance(config, Mapping) else {}


def chat_holder(row: Mapping[str, Any]) -> str | None:
    """The instance id of the agent whose chat this row is, ``None`` for a row that is no agent's chat."""

    session_id, config = str(row.get("id") or ""), row_metadata(row)
    if safe_assignment_token(row.get("source")) == PERSONA_CHAT_SESSION_SOURCE:
        holder = recorded_chat_holder(session_id, config)
    else:
        # A compressed chat's next row, or an agent's helper, names the root it belongs to: only the root is the chat.
        # A reset starts a chat of its own that still names the one before it (``continuation_owner``).
        own = config.get("mission_chat_root_id") == session_id or config.get("_reset_from")
        holder = safe_assignment_token(config.get("persona_instance_id")) if own else None
    return (canonical_persona_instance_id(holder) or holder) if holder else None


def recorded_chat_holder(session_id, config):
    """The recorded holder before alias resolution, including the move ledger's sole exception."""
    config_source = safe_assignment_token(config.get("source"))
    if config_source and config_source != PERSONA_CHAT_SESSION_SOURCE:
        return None

    metadata_owner = safe_assignment_token(config.get("persona_instance_id")) or None
    structural_owner = chat_session_owner_instance_id(session_id)
    if metadata_owner and structural_owner and metadata_owner != structural_owner:
        from agent_runtime.chats.sessions.chat_moves import load_chat_moves

        if load_chat_moves().get(safe_assignment_text(session_id, limit=200) or "") != metadata_owner:
            return None
    return metadata_owner or structural_owner


def agent_chat_sql(alias: str = "sessions", *, continuations: bool = False) -> str:
    """The SQL predicate of an agent's chat among ``sessions`` rows, as :func:`chat_holder` reads one: a stamped root,
    or a row the fork minted. ``continuations``: every row that continues another chat too; only the chat it continues
    says whose it is, so the caller asks :func:`chat_in`. A chat another profile has adopted is that profile's."""

    def fact(key: str) -> str:
        return f"CASE WHEN json_valid({alias}.model_config) THEN json_extract({alias}.model_config,'$.{key}') END"

    chat = f"COALESCE({fact('persona_instance_id')},'')<>'' AND {fact('mission_chat_root_id')}={alias}.id"
    if continuations:
        chat += f") OR ({alias}.parent_session_id IS NOT NULL AND {fact('_delegate_from')} IS NULL"
    return (f"(({alias}.source='{PERSONA_CHAT_SESSION_SOURCE}' OR ({chat})) "
            f"AND COALESCE({alias}.end_reason,'')<>'{END_REASON_ADOPTED}')")


def _profile_store_scopes() -> list[ChatSessionScope]:
    """Every profile's chat store, the chat head's last, whether or not it is there: opening it says that."""

    from hermes_cli.profiles import get_profile_dir, list_profile_names

    head = chat_session_db.chat_session_db_path().parent
    homes = list(without_path(map(get_profile_dir, list_profile_names()), head))
    return [ChatSessionScope(home, ChatHeadSource.INSTANCE_RECORDED) for home in (*homes, head)]


def profile_at(home: Path) -> str | None:
    """The profile whose home is *home*, by the name a client asks for it with; None when no profile's is."""

    from hermes_cli.profiles import get_profile_dir, list_profile_names

    return next((name for name in list_profile_names() if same_path(get_profile_dir(name), home)), None)


@contextmanager
def open_chat_stores(*, plain: bool = False) -> Iterator[list[tuple[ChatSessionScope, Any | None]]]:
    """Every chat store opened read-only, the chat head's last; ``None`` for one that is there and did not open.
    ``plain``: for a caller that never searches, as ``chat_session_db.open_chat_session_db`` says."""

    with ExitStack() as readers:
        stores = ((scope, readers.enter_context(chat_session_db.chat_session_db_read_scope(scope, plain=plain)))
                  for scope in _profile_store_scopes())
        # Asked of the few that did not open alone: a list opens every agent's store, each once.
        yield [(scope, db) for scope, db in stores
               if db is not None or chat_session_db.chat_session_store_exists(scope)]


def chat_in(db: Any, session_id: str, scope: ChatSessionScope | None = None) -> ChatRecord | None:
    """The chat *session_id* as *db* holds it, or ``None``."""

    row = owner_row(db, session_id)
    if row is None or row.get("end_reason") == END_REASON_ADOPTED:
        return None
    root_id = next(iter(db.lineage.lineage(session_id)), session_id)
    root = row if root_id == session_id else owner_row(db, root_id) or row
    return ChatRecord(session_id, scope, row, root, chat_holder(root))


def is_story(session_db: Any, session_id: str) -> bool:
    """Whether the chat *session_id*, its root or any part of it, is a story, said of itself or by the chat it goes on
    from (a branch, a helper's, ``/new``, a compressed part). Ask the store that holds it: one *session_db* does not
    hold has not begun, so it is none. Raises ``ValueError`` when that cannot be told (:attr:`ChatRecord.story`); the
    caller then treats it as a story."""

    chat = chat_in(session_db, session_id)
    return chat is not None and chat.story


def keep_what_it_goes_on_from(db: Any, session_id: str) -> None:
    """Write on a new branch's own row what it keeps of the chat it was made from, while that one is there to say it."""

    row = owner_row(db, session_id)
    if row is not None and (kept := kept_facts(row_metadata(row))):
        db.sessions.patch_model_config(session_id, kept)


@contextmanager
def open_chat(session_id: str, *, likely_home: Path | None = None) -> Iterator[tuple[ChatRecord, Any]]:
    """``(chat, reader)`` of the saved chat *session_id*, from whichever store holds it, or :class:`ChatNotFound`.
    Checks no account: the caller asks :meth:`ChatRecord.require_owner`. *likely_home*: the profile whose store is
    read first, for a caller that was told it; every store is still asked, the chat head's last."""

    for _look in range(2):
        unread = moved = False
        *homes, head = _profile_store_scopes()
        if likely_home is not None:
            others = set(without_path((scope.head_home for scope in homes), likely_home))
            homes.sort(key=lambda scope: scope.head_home in others)
        for scope in (*homes, head):
            with chat_session_db.chat_session_db_read_scope(scope) as db:
                if db is None:
                    unread = unread or chat_session_db.chat_session_store_exists(scope)
                elif (chat := chat_in(db, session_id, scope)) is not None:
                    yield chat, db
                    return
                else:
                    moved = moved or owner_row(db, session_id) is not None
        # The head, read last, says the chat went to its agent's own store: it may have got there after that one was read.
        # MUTATION: look once and test_a_chat_that_moves_while_it_is_opened_is_found answers "no such chat".
        if not moved:
            break
    raise ChatNotFound("session_db_unavailable" if unread else "session_not_found")


@contextmanager
def open_chat_writer(session_id: str) -> Iterator[Any]:
    """The writer on the store that holds *session_id*, or :class:`ChatNotFound`. Checks no account."""

    with open_chat(session_id) as (chat, _):
        scope = chat.scope
    db = chat_session_db.open_chat_session_db(scope, access=chat_session_db.SessionDbAccess.WRITE)
    if db is None:
        raise ChatNotFound("session_db_unavailable")
    try:
        yield db
    finally:
        db.close()


def account_reads_chat(session_id: str, client_scope: str | None) -> bool:
    """Whether the account may see what this agent's chat runs: the chat list's own rule. False for no account, and
    for a chat that no store holds, that no agent holds or that does not read."""

    if not session_id or not client_scope:
        return False
    try:
        with open_chat(session_id) as (chat, _):
            chat.require_owner(client_scope)
            return chat.instance_id is not None
    except (ChatNotFound, ValueError):
        return False


def chat_agent(session_id: str) -> str | None:
    """The agent instance that holds the chat; ``None`` for one no agent holds or no store holds yet. A store that
    may hold it and does not read raises :class:`ChatNotFound`."""

    try:
        with open_chat(session_id) as (chat, _):
            return chat.instance_id
    except ChatNotFound as exc:
        if exc.reason == "session_not_found":
            return None
        raise


def asking_agent(session_id: str) -> str | None:
    """The agent a turn in the chat *session_id* works for, as the chat's record says and never as its id is spelled: a
    helper's run is its agent's. ``None`` for a chat the person's own terminal opened. Any other chat with no recorded
    agent, one no store holds and one that does not read raise :class:`ChatNotFound`: nobody knows who asks there."""

    with open_chat(session_id) as (chat, _):
        root, holder = chat.root, chat.instance_id
        source, facts = safe_assignment_token(root.get("source")), row_metadata(root)
        if holder is None and source != PERSONA_CHAT_SESSION_SOURCE and (
                named := safe_assignment_token(facts.get("persona_instance_id"))):
            holder = canonical_persona_instance_id(named) or named
        # MUTATION: skip this and test_a_chat_nobody_holds_acts_for_nobody reddens.
        if holder is None and (source not in TERMINAL_SOURCES or root.get(UNSTAMPED) is True):
            raise ChatNotFound("chat_agent_unknown")
        return holder


def chat_store_home(session_id: str) -> Any:
    """The home whose store holds the chat; ``None``, the running home, for a session no store holds yet. A store that
    may hold it and does not read raises :class:`ChatNotFound`."""

    try:
        with open_chat(session_id) as (chat, _):
            return chat.scope.head_home
    except ChatNotFound as exc:
        # MUTATION: answer None here too and the same test's unread store sends a chat's goal to the running home.
        if exc.reason == "session_not_found":
            return None
        raise
