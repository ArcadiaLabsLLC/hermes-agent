"""One saved chat for a caller that names it: whether it is there, whose it is, and whether they may read it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.chats import ChatNotFound, chat_in, open_chat
from agent_runtime.chats import owner_row
from agent_runtime.workspace_access import AccessReader
from agent_runtime.chats import (
    ConversationOwnerError, recorded_client_scope, require_episode_owner, require_session_owner)
from agent_runtime.chat_history.read_words import (
    ChatReadStatus,
)

__layer__ = "lanes"
__all__ = [
    "ArtifactReader",
    "ChatSessionReadRefused",
    "ExistingChatSession",
    "chat_owner_refusal",
    "episode_chat_matches",
    "existing_chat_session",
    "existing_chat",
    "share_owned_chat",
    "verified_turn_account",
]


class ChatSessionReadRefused(ValueError):
    def __init__(self, envelope: dict[str, Any]):
        self.envelope = envelope
        super().__init__(envelope["error_kind"])


@dataclass(frozen=True)
class ExistingChatSession:
    db: Any
    scope: Any
    row: dict[str, Any]
    owner: str | None


@contextmanager
def existing_chat_session(*, session_id: str, client_scope: str | None = None,
                          change: bool = False) -> Iterator[ExistingChatSession]:
    """One read-only, owner-checked door for transcript and session inspection (``chat_record.open_chat``). ``change``:
    the caller goes on to change what the agent may do in the chat (``ChatRecord.require_owner``)."""
    try:
        with open_chat(session_id) as (chat, db):
            try:
                owner = chat.require_owner(client_scope, change=change)
            except ConversationOwnerError as exc:
                raise ChatSessionReadRefused({"ok": False, "error_kind": exc.reason}) from exc
            yield ExistingChatSession(db, chat.scope, chat.row, owner)
    except ChatNotFound as exc:
        raise ChatSessionReadRefused({"ok": False, "error_kind": exc.reason}) from exc


@dataclass(frozen=True, slots=True)
class ArtifactReader(AccessReader):
    """One authenticated reader (``workspaces.AccessReader``'s three facts). A chat answers by the account the
    reader names, the operator's connection included; only the operator naming no account reads every chat and
    orphan evidence."""

    # Only this one dispatcher call. Each GET and save gets a new reader.
    _sessions: dict[str, bool] = field(default_factory=dict, init=False, compare=False, repr=False)

    def admits(self, session_id: Any) -> bool:
        if self.unbounded:
            return True
        if not self.scope or not isinstance(session_id, str) or not session_id.strip():
            return False
        if session_id not in self._sessions:
            self._sessions[session_id] = self._owns(session_id)
        return self._sessions[session_id]

    def _owns(self, session_id: str) -> bool:
        try:
            with existing_chat_session(session_id=session_id, client_scope=self.scope) as chat:
                return chat.owner == self.scope
        except Exception:
            # No row, ambiguous head, corrupt metadata or unavailable store.
            return False


def verified_turn_account(session_db: Any, session_id: str, args: Any) -> tuple[str | None] | None:
    """Admit private tools only where the transcript belongs to the sender.

    The CLI constructs the request after authority checks. Neither requested_by nor a session id
    from the wire is evidence of the sender. A forge additionally binds a private monitor id to
    the minted session. A turn the session owner proved this computer started (``_this_computer``) acts for the
    account its chat records. Missing evidence never implies operator authority.
    """
    sender = getattr(args, "client_scope", None)
    monitor = getattr(args, "_lens_monitor_id", None)
    here = getattr(args, "_this_computer", False)
    if not session_id or session_db is None or (sender is None and monitor is None and not here):
        return None
    try:
        row = owner_row(session_db, session_id)
        if here:
            sender = recorded_client_scope(row)
            if sender is None:
                return None
        require_session_owner(row, sender)
        owner = recorded_client_scope(row)
        if sender is not None:
            # An ordinary untagged CLI chat is shared. Even a legitimate sender
            # must not write private tool results into that transcript.
            return (sender,) if owner == sender else None
        require_episode_owner(row, monitor, owner)
        return (owner,)
    except Exception:
        # A missing or unreadable root cannot confer authority on tools.
        return None


def episode_chat_matches(session_id: str, monitor_id: str, owner: str | None) -> bool:
    """A follow-up may never reconfigure permissions on a different chat."""
    try:
        with existing_chat_session(session_id=session_id, client_scope=owner) as session:
            require_episode_owner(session.row, monitor_id, owner)
    except (ChatSessionReadRefused, ConversationOwnerError):
        return False
    return True


def chat_owner_refusal(session_id: str, client_scope: str | None, *, session_db: Any | None = None,
                       ) -> dict[str, Any] | None:
    """The refusal envelope when ``client_scope`` may not read chat ``session_id``, else ``None``.

    The door the history page, search, prompt context, turn audit and workspace share take before
    they hand back a chat's text (content and the operator reads take the same rule through
    :func:`existing_chat_session`): the one owner rule (``conversation_owner.require_session_owner``). An unscoped caller (this install's
    own credential naming no account) keeps its authority and costs nothing; a scoped one reads
    its account's chat and an untagged one and is refused another account's
    (``conversation_owner_changed``). A scoped caller's chat with no saved row in the store it should
    be in has no owner to check, so it is refused (``session_not_found``), as one whose store cannot be
    named or opened is (``chat_scope_unresolved``): never let through unchecked (rows
    ``RT-PKG-READING-A-CHATS-MESSAGES-CHECKS-WHICH-ACCOUNT-OWNS-IT`` and
    ``RT-PKG-A-CHAT-WHOSE-OWNER-IS-NOT-FOUND-IS-REFUSED``)."""

    if client_scope is None:
        return None
    refused = {"ok": False, "session_id": session_id, "error": "This conversation belongs to another account."}
    try:
        with (open_chat(session_id) if session_db is None
              else nullcontext((chat_in(session_db, session_id), session_db))) as (chat, _):
            if chat is None:
                raise ChatNotFound("session_not_found")
            # MUTATION: skip this call and test_chat_history_owner's other-account read answers 200.
            chat.require_owner(client_scope)
    except ChatNotFound as exc:
        # MUTATION: return None here and test_authority_chat_verbs' other account reads an unknown chat's goal.
        return {**refused, "error_kind": exc.reason, "error": "This chat is no longer saved."}
    except ConversationOwnerError as exc:
        return {**refused, "error_kind": exc.reason}
    except Exception:
        return {**refused, "error_kind": ChatReadStatus.SCOPE_UNRESOLVED,
                "error": "This conversation's owner could not be checked."}
    return None


def existing_chat(session_id: str, *, client_scope: str | None = None) -> dict[str, Any]:
    """``ok`` when the chat is saved and the account may read it, with ``client_scope`` when it has an owner; else the
    typed refusal."""
    try:
        with existing_chat_session(session_id=session_id, client_scope=client_scope) as session:
            return {"ok": True, "session_id": session_id,
                    **({"client_scope": session.owner} if session.owner is not None else {})}
    except ChatSessionReadRefused as exc:
        return exc.envelope


def share_owned_chat(session_id: str, shared: Any, *, client_scope: str | None,
                     share: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    """A share of chat ``session_id`` into a workspace held to the one owner rule: a scoped ``client_scope`` shares
    only a chat its account may read (sharing copies the transcript out), so another account's chat is refused
    with the owner refusal's kind on ``session_id`` before anything opens. ``share(session_db)`` is the share
    itself, handed in by the caller (``runtime.workspace.chat.share`` hands in
    ``workspace_chat_export.share_workspace_chat``); it gets the chat's read handle when ``shared`` is True."""

    from agent_runtime.workspaces import SlotRefused

    # MUTATION: drop this check and test_chat_history_owner's other-account share copies the chat out.
    if session_id and (refused := chat_owner_refusal(session_id, client_scope)) is not None:
        raise SlotRefused(str(refused["error_kind"]), "session_id")
    with ExitStack() as readers:
        session_db = None
        if session_id and shared is True:
            try:
                _, session_db = readers.enter_context(open_chat(session_id))
            except ChatNotFound:
                pass  # the share answers for a chat no store holds
        return share(session_db)
