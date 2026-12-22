"""``persona_chat_session_messages``: one conversation's curated transcript, with an honest read status.

Separate because it is the transcript entry point (the harness CLI, the live
log backfill, the peer directory) — one conversation, not the roster.
"""

from __future__ import annotations

import logging
from pathlib import PurePath
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.chat_turn import (
    INFLIGHT_TURN_STATES, TURN_STATE_PROJECTED,
    latest_delivered_turn, operator_files, operator_images,
)
from agent_runtime.chats.sessions.chat_activity import reserve_chat_read_revision
from agent_runtime.chats.sessions.transcript_order import TURN_SEQ_OPERATOR, TURN_SEQ_TERMINAL
from agent_runtime.chats.sessions.persona_chat_history.history_evidence import history_turn_records
from agent_runtime.chats.sessions import chat_scope_model
from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.chats.sessions import chat_session_policy
from agent_runtime.chats.sessions import chat_session_scope
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.chats.sessions.episode_marks import owner_row
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.workspace_access import AccessReader
from agent_runtime.chats.sessions.conversation_owner import (
    ConversationOwnerError, recorded_client_scope, require_episode_owner, require_session_owner,
)
from agent_runtime.chats.sessions.persona_chat_history.curation import (
    _decode_history_cursor,
    _encode_history_cursor,
    _history_revision,
    _read_raw_messages,
    _safe_curated_messages,
)
from agent_runtime.chats.sessions.persona_chat_history.trace_rows import _bounded_message_tail
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import (
    ChatReadStatus,
    DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    MessageRole,
    TERMINAL_TURN_MARKERS,
    logical_persona_chat_client_message_id,
)

__layer__ = "lanes"
__all__ = [
    "ArtifactReader",
    "RetryAdmission",
    "ChatSessionReadRefused",
    "ExistingChatSession",
    "chat_owner_refusal",
    "episode_chat_matches",
    "existing_chat_session",
    "existing_persona_chat_messages",
    "persona_chat_session_messages",
    "read_owned_persona_chat_trace",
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
def existing_chat_session(*, session_id: str, client_scope: str | None = None) -> Iterator[ExistingChatSession]:
    """One read-only, scope-checked door for transcript and session inspection."""
    scope, refusal = _resolve_scope(session_id, _bounded_message_tail(40))
    if refusal is not None:
        raise ChatSessionReadRefused(refusal)
    if not scope.db_path.is_file():
        raise ChatSessionReadRefused({"ok": False, "error_kind": "session_not_found"})
    with chat_session_db.chat_session_db_read_scope(scope) as db:
        if db is None:
            raise ChatSessionReadRefused({"ok": False, "error_kind": "session_db_unavailable"})
        row = owner_row(db, session_id)
        if row is None:
            raise ChatSessionReadRefused({"ok": False, "error_kind": "session_not_found"})
        try:
            require_session_owner(row, client_scope)
            owner = recorded_client_scope(row)
        except ConversationOwnerError as exc:
            raise ChatSessionReadRefused({"ok": False, "error_kind": exc.reason}) from exc
        yield ExistingChatSession(db, scope, row, owner)


@dataclass(frozen=True, slots=True)
class ArtifactReader(AccessReader):
    """One authenticated reader (``workspaces.AccessReader``'s two facts). A chat answers by the account the
    reader names, the operator's connection included; only the operator naming no account reads every chat and
    orphan evidence."""

    # Only this one dispatcher call. Each GET and save gets a new reader.
    _sessions: dict[str, bool] = field(default_factory=dict, init=False, compare=False, repr=False)

    def admits(self, session_id: Any) -> bool:
        # MUTATION: admit the operator's connection here and test_operator_channel_owner's desktop signed in as
        # another account reads the chat.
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
    the minted session. Missing evidence never implies operator authority.
    """
    sender = getattr(args, "client_scope", None)
    monitor = getattr(args, "_lens_monitor_id", None)
    if not session_id or session_db is None or (sender is None and monitor is None):
        return None
    try:
        row = owner_row(session_db, session_id)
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
    db, owned = session_db, ExitStack()
    try:
        if db is None:
            scope, refusal = _resolve_scope(session_id, _bounded_message_tail(1))
            if refusal is not None:
                return {**refused, "error_kind": ChatReadStatus.SCOPE_UNRESOLVED,
                        "error": "This conversation's owner could not be checked."}
            if not scope.db_path.is_file():
                return {**refused, "error_kind": "session_not_found", "error": "This chat is no longer saved."}
            db = owned.enter_context(chat_session_db.chat_session_db_read_scope(scope))
            if db is None:
                return {**refused, "error_kind": ChatReadStatus.SCOPE_UNRESOLVED,
                        "error": "This conversation's owner could not be checked."}
        row = owner_row(db, session_id)
        if row is None:
            # MUTATION: return None here and test_authority_chat_verbs' other account reads the chat's goal.
            return {**refused, "error_kind": "session_not_found", "error": "This chat is no longer saved."}
        # MUTATION: skip this call and test_chat_history_owner's other-account read answers 200.
        require_session_owner(row, client_scope)
    except ConversationOwnerError as exc:
        return {**refused, "error_kind": exc.reason}
    except Exception:
        return {**refused, "error_kind": ChatReadStatus.SCOPE_UNRESOLVED,
                "error": "This conversation's owner could not be checked."}
    finally:
        owned.close()
    return None


def existing_persona_chat_messages(*, session_id: str, before: str | None = None,
                                  check_only: bool = False, client_scope: str | None = None) -> dict[str, Any]:
    """Attach to an existing transcript without creating a database or session."""
    try:
        with existing_chat_session(session_id=session_id, client_scope=client_scope) as session:
            evidence = {"client_scope": session.owner} if session.owner is not None else {}
            if check_only:
                return {"ok": True, "session_id": session_id, **evidence}
            return {**_with_chat_scope(persona_chat_session_messages(
                session_id=session_id, before=before, limit=_bounded_message_tail(40),
                session_db=session.db, client_scope=client_scope), session.scope), **evidence}
    except ChatSessionReadRefused as exc:
        return exc.envelope


def persona_chat_session_messages(
    *,
    session_id: str,
    limit: int = DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    before: str | None = None,
    session_db: Any | None = None,
    client_scope: str | None = None,
) -> dict[str, Any]:
    """Paged on-demand read of one persona chat session's complete transcript.

    ``client_scope``: the account asking; another account's chat is refused before anything is
    read (:func:`chat_owner_refusal`).

    Backs ``harness persona chat history`` — the fetch that replaces the message
    tail S2 evicts from the steady-state frame. Each page is bounded, but the
    opaque ``before`` cursor can walk all curated rows across the root's native
    compression lineage. The log IS the history: no new storage, just a
    per-session read of the durable SessionDB the frame previously projected.

    Three steps: :func:`_resolve_scope` (which store answers, or a typed
    refusal), the curated read, :func:`_page` (the cursor and the envelope).
    """

    revision = reserve_chat_read_revision()
    bounded = _bounded_message_tail(limit)
    scope = None
    db = session_db
    if db is None:
        scope, refusal = _resolve_scope(session_id, bounded)
        if refusal is not None:
            return refusal
    with (nullcontext(db) if db is not None else chat_session_db.chat_session_db_read_scope(scope)) as db:
        if db is not None and (refusal := chat_owner_refusal(session_id, client_scope, session_db=db)) is not None:
            return _with_chat_scope(refusal, scope)
        messages, status, unread = _safe_curated_messages(db, session_id=session_id)
        if unread is not None:
            # A read that did not happen is NOT an empty conversation. This used to
            # return the full success envelope — ``ok: True``, ``count: 0``,
            # ``redaction_status: "safe"`` — byte-identical to a genuinely empty
            # chat, so an operator concluded their messages were lost and an agent
            # hunting a missing turn was told authoritatively there were none.
            return _with_chat_scope(
                {
                    "ok": False,
                    "error_kind": unread["error_kind"],
                    "error": unread["detail"],
                    "session_id": session_id,
                    "limit": bounded,
                },
                scope,
            )
        return _with_chat_scope(
            {**_page(messages, session_id=session_id, bounded=bounded, before=before, status=status, db=db,
                     client_scope=client_scope),
             "read_revision": revision},
            scope,
        )


def _resolve_scope(session_id: str, bounded: int) -> tuple[Any, dict[str, Any] | None]:
    """The conversation's own chat scope, or a typed refusal envelope when no store may answer.

    Self-resolved acquisition is PER-CONVERSATION: the persona instance bound to
    this session may record where its transcript lives (the INSTANCE_RECORDED
    rung), and the resolved scope rides every envelope this read returns so an
    empty page always says which state.db answered. A caller that passes its own
    ``session_db`` owns the acquisition and its provenance; none of this applies
    to it.
    """

    scope = chat_session_scope.resolve_chat_session_scope(session_id=session_id)
    if scope.mismatch is not None:
        # Two AUTHORITIES disagree about where this conversation lives.
        # Serving the read from either would risk answering from the wrong
        # store — a well-formed empty page — so neither side is silently
        # preferred; the refusal names both heads.
        return scope, _scope_refusal(
            ChatReadStatus.SCOPE_MISMATCH,
            (
                "this conversation's persona instance records its transcript home at "
                f"{scope.mismatch.recorded_head} but "
                f"{scope.mismatch.resolved_source.value} resolves "
                f"{scope.mismatch.resolved_head}; reading either could answer from "
                "the wrong store, so this read refuses instead of returning a "
                "plausible empty page. Align HERMES_HEAD_HOME with the recorded "
                "home, or re-open the chat under the intended head."
            ),
            session_id=session_id,
            bounded=bounded,
            scope=scope,
        )
    ambient = scope.source is chat_scope_model.ChatHeadSource.AMBIENT_HOME
    if ambient and not chat_session_policy.ambient_chat_reads_allowed():
        # "I do not know where to look" must not render as "no messages".
        # Rare by construction after the machine root anchor: an anchored
        # machine resolves the shared-root pointer even ambiently, so this
        # fires only where NOTHING ever recorded the operator root.
        return scope, _scope_refusal(
            ChatReadStatus.SCOPE_UNRESOLVED,
            (
                "no authority names the operator chat database from this process; "
                "reading the degraded ambient fallback would answer from whichever "
                "state.db this process happens to resolve — a well-formed empty "
                "page indistinguishable from a real one. Set HERMES_HEAD_HOME, or "
                "start `harness serve` once so the head pointer and machine root "
                "anchor are published, or set HERMES_ALLOW_AMBIENT_CHAT_READS=1 to "
                "accept the guess on a deliberately single-root setup."
            ),
            session_id=session_id,
            bounded=bounded,
            scope=scope,
        )
    if ambient:
        logging.getLogger(__name__).warning(
            "chat read for %s is using the degraded AMBIENT chat scope (%s) "
            "because HERMES_ALLOW_AMBIENT_CHAT_READS is set — its answer is a "
            "guess about which state.db holds this conversation",
            session_id,
            scope.db_path,
        )
    return scope, None


def _scope_refusal(
    kind: ChatReadStatus, error: str, *, session_id: str, bounded: int, scope: Any
) -> dict[str, Any]:
    return {
        "ok": False,
        "error_kind": kind,
        "error": error,
        "session_id": session_id,
        "limit": bounded,
        "chat_scope": scope.payload(),
    }


@dataclass(frozen=True)
class _RetryDecision:
    action: str = "none"
    reason: str | None = None
    images: tuple[str, ...] = ()
    files: tuple[Any, ...] = ()
    missing: tuple[str, ...] = ()

    def wire(self, target):
        return {"action": self.action, "retry_of": target if self.action != "none" else None,
                "reason": self.reason}


class RetryAdmission:
    """One journal snapshot per page or lease-held send. Never cache attachment availability."""

    def __init__(self, session_id, db, *, current=None, messages=None, origin_for=None):
        visible = _read_raw_messages(db, session_id) if messages is None else messages
        records = history_turn_records(db, session_id, visible, origin_for=origin_for)
        self.current = current
        self.by_id = {r["client_message_id"]: r for r in records}
        own = [r for r in records if not r.get("_history_source_session")]
        self.latest = latest_delivered_turn(own, current=current or "")
        self.successors = {}
        for row in own:
            if row.get("retry_of") and row["client_message_id"] != current:
                self.successors.setdefault(row["retry_of"], set()).add(row["state"])

    def decide(self, target, *, supplied_media=False):
        record = self.by_id.get(target)
        if not record or target == self.current:
            return _RetryDecision(reason="evidence_missing")
        if record.get("_history_source_session"):
            return _RetryDecision(reason="wrong_root")
        state = record["state"]
        successors = self.successors.get(target, set())
        if state in TERMINAL_TURN_MARKERS:
            if successors:
                return _RetryDecision(reason="superseded")
            action = "retry"
        elif state == TURN_STATE_PROJECTED:
            if TURN_STATE_PROJECTED in successors:
                return _RetryDecision(reason="superseded")
            if target != self.latest:
                return _RetryDecision(reason="not_latest")
            if successors & INFLIGHT_TURN_STATES:
                return _unsettled_retry(successors)
            action = "redo_on_model"
        else:
            return _unsettled_retry({state})
        return _RetryDecision(action) if supplied_media else _retry_media(record, action)


def _unsettled_retry(states):
    return _RetryDecision(reason="in_flight" if states & INFLIGHT_TURN_STATES else "evidence_missing")


def _retry_media(record, action):
    # Stored paths are evidence of a name only. Resolve through the content stores again.
    images, files, missing = [], [], []
    for kind, resolver, sink in (
        ("pending_user_images", operator_images.resolve_refs, images),
        ("pending_user_files", operator_files.resolve_refs, files),
    ):
        for stored in record.get(kind) or ():
            name = PurePath(str(stored)).name
            try:
                sink.extend(resolver([f"sha256:{name}"]))
            except (operator_images.OperatorImagesInvalid, operator_files.OperatorFilesInvalid, OSError):
                missing.append(name)
    if missing:
        return _RetryDecision(reason="attachment_missing", missing=tuple(missing))
    return _RetryDecision(action, images=tuple(map(str, images)), files=tuple(files))


def _origin_reader(db, session_id, client_scope):
    if client_scope and recorded_client_scope(session_record_row(db, session_id) or {}) == client_scope:
        from agent_runtime.agents import install_id

        return install_id(), client_scope, session_id
    return None


def _page_with_evidence(messages, start, end, db, session_id, client_scope):
    """Choose a single boundary per logical turn before slicing. Keep the memo and digest pristine."""
    page = messages[start:end]
    if not page:
        return page
    boundary = {}
    for index, row in enumerate(messages):
        raw = row.get("client_message_id")
        if not raw:
            continue
        if row.get("turn_seq") == TURN_SEQ_TERMINAL:
            target = logical_persona_chat_client_message_id(raw) if row["role"] == MessageRole.AGENT else raw
            boundary[target] = index
        elif row.get("turn_seq") == TURN_SEQ_OPERATOR:
            boundary.setdefault(raw, index)
    decisions = RetryAdmission(session_id, db, messages=messages,
                               origin_for=_origin_reader(db, session_id, client_scope))
    for index, row in enumerate(page):
        # Display ordering can renumber even a final row when tokens collide.
        # Only the recorded native row and the raw request key establish membership.
        if row["role"] != MessageRole.AGENT:
            continue
        key = logical_persona_chat_client_message_id(row.get("client_message_id"))
        record = decisions.by_id.get(key, {})
        if (record.get("origin") and not record.get("_history_source_session")
                and row.get("turn_id") == record["turn_id"]
                and row.get("id") == record.get("native_assistant_message_id")):
            page[index] = {**row, "origin": record["origin"]}
    for target, index in boundary.items():
        if start <= index < end:
            row = messages[index]
            choice = decisions.decide(target)
            if row.get("turn_seq") != TURN_SEQ_TERMINAL and choice.action != "none":
                choice = _RetryDecision(reason="evidence_missing")
            page[index - start] = {**page[index - start], "retry_offer": choice.wire(target)}
    return page


def _page(
    messages: list[dict[str, Any]],
    *,
    session_id: str,
    bounded: int,
    before: str | None,
    status: str,
    db: Any,
    client_scope: str | None,
) -> dict[str, Any]:
    """One page ending before the ``before`` cursor's row (or at the newest), as the read's envelope."""

    end = len(messages)
    if before:
        cursor = _decode_history_cursor(before)
        if cursor is None or cursor.get("session_id") != session_id:
            return _cursor_refusal(
                "history cursor is malformed or belongs to another session", session_id
            )
        before_id = safe_assignment_text(cursor.get("before_id"), limit=160)
        match = next(
            (index for index, row in enumerate(messages) if row.get("id") == before_id),
            None,
        )
        if match is None:
            return _cursor_refusal("history cursor no longer resolves in this session", session_id)
        end = match
    start = max(0, end - bounded)
    page = _page_with_evidence(messages, start, end, db, session_id, client_scope)
    has_more = start > 0
    return {
        "ok": True,
        "session_id": session_id,
        "limit": bounded,
        "count": len(page),
        "total_count": len(messages),
        "has_more": has_more,
        "next_before": (
            _encode_history_cursor(session_id, page[0]["id"])
            if has_more and page
            else None
        ),
        "history_revision": _history_revision(session_id, messages, session_db=db),
        "redaction_status": status,
        "messages": page,
    }


def _cursor_refusal(error: str, session_id: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error_kind": ChatReadStatus.INVALID_CURSOR,
        "error": error,
        "session_id": session_id,
    }


def _with_chat_scope(envelope: dict[str, Any], scope: Any) -> dict[str, Any]:
    """Stamp the ACTUAL per-conversation scope onto a self-resolved envelope.

    ``attach_root_observability`` at the CLI verb resolves the PROCESS-level
    scope and never overwrites an existing key, so stamping here is what makes
    the envelope state the conversation's true frame of reference — including
    the ``instance_recorded`` rung the process-level resolution cannot see.
    ``scope`` is ``None`` when the caller supplied its own ``session_db``; its
    provenance is unknown here, so nothing is claimed about it.
    """

    if scope is not None:
        envelope["chat_scope"] = scope.payload()
    return envelope


def read_owned_persona_chat_trace(persona_instance_id: str, client_scope: str | None,
                                  ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """``(trace, refusal)``: ``trace.read_persona_chat_trace`` held to the one owner rule. ``refusal`` is
    :func:`chat_owner_refusal`'s envelope when ``client_scope`` may not read the trace's chat (``trace`` is
    then ``None``); otherwise ``trace`` is the read's answer and ``refusal`` is ``None``."""

    from agent_runtime.chats.sessions.persona_chat_history.trace import read_persona_chat_trace

    # MUTATION: answer ``{"entries": []}`` here and test_a_chats_trace_is_the_frames_trace_row reddens.
    trace = read_persona_chat_trace(persona_instance_id)
    session_id = (trace or {}).get("session_id")
    # MUTATION: skip this check and test_a_device_cannot_read_another_accounts_chat_trace reddens.
    if session_id and (refused := chat_owner_refusal(session_id, client_scope)) is not None:
        return None, refused
    return trace, None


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
            scope = chat_session_scope.resolve_chat_session_scope(session_id=session_id)
            session_db = readers.enter_context(chat_session_db.chat_session_db_read_scope(scope))
        return share(session_db)
