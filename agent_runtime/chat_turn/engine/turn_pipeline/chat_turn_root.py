"""The chat root a ``mission chat message`` turn writes: the timed store open and, for a turn that named no session, its find-or-mint.

Separate because the root is the turn's first durable side effect: the send-root mint and its title, and the
dispatching chat's owner scope the mint takes, live here; ``chat_turn_anchor`` has already decided the target.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import time
from dataclasses import replace
from agent_runtime.chats import resolve_conversation_chat_scope
from agent_runtime.running_work import (
    derive_dispatch_title,
    resolve_dispatch_session_decision,
    session_established_payload,
)
from agent_runtime.agents import RetiredPersonaInstanceError, resolve_default_chat_session_id_for_instance
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.chats import mint_chat_root
from agent_runtime.chats import ConversationOwnerError, session_client_scope
from agent_runtime.chats import PersonaChatMintError
from agent_runtime.chats import (
    PersonaChatPersistenceError,
    default_persona_session_db as _default_persona_session_db,
    persona_session_db_for,
)
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
    publish_persona_chat_send_refused_event,
)
from .chat_request import (
    _mission_chat_caller_refusal,
    _mission_chat_retired_target_refusal,
    retired_persona_instance_payload,
)
from .chat_turn_anchor import ResolvedTurn, TurnRefused, publish_pre_lease_refusal

__layer__ = "lanes"
__all__ = [
    "establish_omitted_session",
    "open_turn_session_db",
]


def open_turn_session_db(args, turn: ResolvedTurn):
    """The timed SessionDB open: ``(session_db, open_ms)``; refused after a ``chat_session_db_unavailable`` refusal.

    It runs once the target instance is known: the instance's chat head (its own profile for a
    ``per_profile`` record, the process head otherwise) names the store this turn writes.

    chat-turn-prep Stage 4 MEASURES the open before deciding to pool it: every turn constructs a
    fresh ``SessionDB`` whose writer-path constructor runs ``_init_schema`` (DDL, FTS probe, column
    reconcile) plus the WAL checks, and the pooling remedy is gated on this number, not on the code
    shape. ``time.monotonic`` so an NTP step cannot poison a duration. The value is folded into the
    durable record's ``profile_timing`` block; a turn that fails here never reaches that fold, so
    the key stays ABSENT rather than reporting the cost of an open that did not succeed.
    """
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState

    _session_db_open_started = time.monotonic()
    try:
        session_db = persona_session_db_for(
            resolve_conversation_chat_scope(
                session_id=turn.session_id or None,
                persona_instance_id=turn.persona_instance_id,
                instance_store=turn.instance_store,
            ),
            process=_default_persona_session_db,
        )
    except PersonaChatPersistenceError as exc:
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.FAILED,
            "error_kind": ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE,
            "persistence_operation": exc.operation,
            "error": str(exc),
            "persona_id": turn.normalized_persona,
            "next_expected": "restore canonical persona chat transcript storage and retry the message",
        }
        mission_chat_emit(args, data)
        raise TurnRefused(2)
    _session_db_open_ms = max(
        0, int((time.monotonic() - _session_db_open_started) * 1000)
    )
    return session_db, _session_db_open_ms


def establish_omitted_session(args, turn: ResolvedTurn, session_db, peer) -> ResolvedTurn:
    """The thread of a turn that named no session: the target's current root, or a fresh mint.

    The target is decided by policy, through the canonical resolve-or-mint chokepoint, never a new
    random session per send (that orphaned the relay lane on 2026-07-18). Fresh-vs-continue has ONE
    authority (``agent_runtime.running_work.dispatch.dispatch_session_policy``): the flag is
    tri-state and "unset" is answered by deployment policy, by default ``new_per_dispatch`` (a
    dispatched task gets its own thread instead of a mega-thread re-fed every turn). The CLI/serve
    lane's ``--new-session`` is store_true, so an operator console send arrives as an explicit False
    and keeps continuing the target's current default thread. ``open_chat`` repoints the instance's
    default pointer onto whatever thread this turn established, and the instance that resolved the
    root or mint is the one it binds (the omitted-session mirror of the explicit branch's adoption;
    a second local once let the sibling-steal guard refuse every placement-routed send's own root).

    The current root is resolved UNCONDITIONALLY, even before a mint, read-only: the thread a
    dispatch supersedes is the lineage a later reader follows back (``_dispatched_from``,
    ``predecessor_session_id``).

    PRE-MINT GATE: the mint is this turn's first DURABLE side effect (a titled row, then a repoint
    of the default-thread pointer), so the refusals decidable from ``args`` alone, and the read-only
    retired-target pre-flight, run FIRST; otherwise every refused or retried dispatch littered an
    empty thread and stole the pointer ``new_session:false`` follows. Their session-bearing sites
    later stay as defense in depth for the explicit-session lane. Only the retired-target arm is a
    pre-lease guard kind with a durable refusal event; the caller arms (missing message, invalid
    model override) are argument validation.

    The mint reports the lineage it actually RECORDED, so the envelope and ``_dispatched_from``
    agree, including on a retry of the same client_message_id (whose ``existing_root`` is by then
    this very thread).
    """
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind

    normalized_persona, persona_instance_id = turn.normalized_persona, turn.persona_instance_id
    dispatch_decision = resolve_dispatch_session_decision(
        session_id=None,
        new_session=getattr(args, "new_session", None),
    )
    existing_root = None if peer else resolve_default_chat_session_id_for_instance(
        turn.instance_store,
        persona_id=normalized_persona,
        persona_instance_id=persona_instance_id,
    )
    if existing_root and not dispatch_decision.mint:
        session_id = existing_root
        session_established = session_established_payload(
            dispatch_decision, fresh=False, predecessor_session_id=None
        )
    else:
        premint_refusal = _mission_chat_caller_refusal(
            args,
            persona_id=normalized_persona,
            persona_instance_id=persona_instance_id,
        ) or _mission_chat_retired_target_refusal(
            turn.instance_store,
            persona_id=normalized_persona,
            persona_instance_id=persona_instance_id,
        )
        if premint_refusal is not None:
            if premint_refusal.get("error_kind") == ChatErrorKind.RETIRED_PERSONA_INSTANCE:
                publish_pre_lease_refusal(turn, turn.session_id, ChatErrorKind.RETIRED_PERSONA_INSTANCE)
            mission_chat_emit(args, premint_refusal)
            raise TurnRefused(2)
        minted, refused = _mint_send_root(
            args, instance_store=turn.instance_store, session_db=session_db,
            normalized_persona=normalized_persona, persona_instance_id=persona_instance_id,
            client_message_id=turn.client_message_id, session_id=turn.session_id,
            mint_title=_mint_title(args, turn, dispatch_decision),
            existing_root=existing_root, requested_by_session=turn.requested_by_session, peer=peer,
        )
        if refused is not None:
            raise TurnRefused(refused)
        session_id = minted.session_id
        if peer:
            from agent_runtime.chat_turn.engine.chat_turn_reservations import bind_peer_turn_root
            from agent_runtime.chat_turn.engine import turn_secrets

            bind_peer_turn_root(turn_secrets.current_turn_request_id(), peer, session_id)
        session_established = session_established_payload(
            dispatch_decision,
            fresh=True,
            predecessor_session_id=minted.dispatched_from.get(
                "predecessor_chat_session_id"
            ),
        )
    args.session_id = session_id
    return replace(turn, session_id=session_id, session_established=session_established)


def _mint_title(args, turn: ResolvedTurn, dispatch_decision) -> str:
    """A fresh thread is only navigable if it is NAMED (nine identical "QA Agent chat" rows are worse
    than the mega-thread they replaced). A deliberate fresh dispatch takes the explicit title, else
    the task it carries; a first-ever STICKY mint (the console's first message) keeps the durable
    per-persona title."""
    persona_thread_title = (
        f"{safe_assignment_text(getattr(turn.persona, 'display_name', None), limit=120) or turn.normalized_persona} chat"
    )
    requested_title = safe_assignment_text(getattr(args, "title", None), limit=120)
    if not dispatch_decision.mint:
        return persona_thread_title
    return (
        requested_title
        or derive_dispatch_title(getattr(args, "message", None))
        or persona_thread_title
    )


def _dispatching_chat_owner(session_db, requested_by_session) -> str | None:
    """The owner scope of the chat an agent relay was sent from, or None.

    An agent's ``agent_chat_send`` (inline or detached) reaches this lane with the
    sender's chat root as ``requested_by_session`` and no ``client_scope``. The
    teammate thread it mints is part of that operator's conversation, so it takes
    the dispatching chat's owner; without it the operator's own Open thread is
    refused ``conversation_owner_changed`` (Eternia MC-NATIVE-ACCEPT-REPAIRS step 4).
    The sender's row is read where the turn writes, else on its own chat head.
    An unreadable or unscoped sender mints unscoped, as before.
    """

    if not requested_by_session:
        return None
    try:
        row = session_record_row(session_db, requested_by_session)
        if row is None:
            from agent_runtime.chats import chat_session_db_read_scope

            scope = resolve_conversation_chat_scope(session_id=requested_by_session)
            with chat_session_db_read_scope(scope) as sender_db:
                if sender_db is None:
                    return None
                row = session_record_row(sender_db, requested_by_session)
        return session_client_scope(row) if row is not None else None
    except Exception:
        return None


def _mint_send_root(args, *, instance_store, session_db, normalized_persona, persona_instance_id,
                    client_message_id, session_id, mint_title, existing_root, requested_by_session, peer=None):
    """The send lane's fresh-root mint through the ONE mint (``mint_chat_root``), its typed refusals
    emitted here: ``(minted, None)``, or ``(None, exit_code)`` once the refusal frame is out."""
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState

    try:
        minted = mint_chat_root(
            instance_store=instance_store,
            session_db=session_db,
            persona_id=normalized_persona,
            persona_instance_id=persona_instance_id,
            idempotency_key=(
                safe_assignment_text(getattr(args, "idempotency_key", None), limit=240)
                or f"send:{client_message_id}"
            ),
            title=mint_title,
            peer_install_id=peer, select=peer is None,
            dispatched_from={
                "predecessor_chat_session_id": existing_root,
                "requested_by_session": requested_by_session,
            },
            # A scoped client's first send mints the chat it will list: without the owner mark
            # the root is unscoped, the Launcher's chat list omits it after a relaunch and
            # every scoped history read of it refuses `conversation_owner_changed`
            # (RT-CHAT-MESSAGE-MINT-UNSCOPED, Eternia MC-CONSOLE-FIRST-SEND-CHAT-UNSCOPED-DROPS-FROM-DIRECTORY).
            # A relay carries no scope of its own: the thread it mints for the teammate belongs
            # to whoever owns the dispatching chat (RT-RELAY-THREAD-REFUSES-ITS-OWN-OPERATOR).
            client_scope=(
                getattr(args, "client_scope", None)
                or _dispatching_chat_owner(session_db, requested_by_session)
            ),
        )
    except RetiredPersonaInstanceError as exc:
        # What this handler guarantees is the TYPE. An unhandled raise
        # here was the untyped traceback the operator saw instead of a
        # refusal.
        #
        # What reaches it: a target already retired when the mint began
        # (a caller that skipped the pre-flight above by another road,
        # or a `retire` that landed in the gap between the pre-flight
        # and the mint), AND a `retire` that lands inside the mint lane
        # itself. Both now arrive with nothing left behind: the mint
        # asserts bindability before its first durable write and BINDS
        # before its first session-visible one, so a refusal from either
        # point precedes the titled row that used to survive it.
        data = retired_persona_instance_payload(exc)
        # Pre-lease refusal, same as the pre-flight arm above — durably
        # recorded via `publish_persona_chat_send_refused_event`. No
        # `session_id` yet: the mint that would have established one
        # never completed.
        publish_persona_chat_send_refused_event(
            session_id=session_id,
            client_message_id=client_message_id,
            persona_id=normalized_persona,
            persona_instance_id=persona_instance_id,
            error_kind=ChatErrorKind.RETIRED_PERSONA_INSTANCE,
        )
        mission_chat_emit(args, data)
        return None, 2
    except PersonaChatPersistenceError as exc:
        # The mint's OTHER typed refusal, and the newer one: the bind
        # landed and the transcript row did not, so the mint retracted
        # the bind and reports the failure rather than returning a root
        # that dereferences nowhere. Same frame the commit phase below
        # emits for the sticky lane — one ``chat_session_persist_failed``
        # vocabulary for "the transcript store would not take it",
        # whichever end of the lane hit it. Without this arm the typed
        # error is merely a better-named traceback.
        #
        # No ``session_id``: the whole point is that this turn never
        # established one. The receipt stays RESERVED, so a retry with
        # the same idempotency key resolves the same root and completes.
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.FAILED,
            "error_kind": ChatErrorKind.CHAT_SESSION_PERSIST_FAILED,
            "persistence_operation": exc.operation,
            "error": str(exc),
            "persona_id": normalized_persona,
            "persona_instance_id": persona_instance_id,
            "next_expected": (
                "restore canonical persona chat transcript storage and retry the message"
            ),
        }
        mission_chat_emit(args, data)
        return None, 2
    except (PersonaChatMintError, ConversationOwnerError) as exc:
        # The shared mint's receipt refusals (a malformed or
        # scope-conflicting idempotency key, a busy mint lock, a
        # replayed root that is gone or owned elsewhere) — typed, never
        # a traceback. The open-chat lane speaks the same codes.
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.FAILED,
            "error_kind": exc.code if isinstance(exc, PersonaChatMintError) else exc.reason,
            "error": safe_assignment_text(str(exc), limit=400),
            "persona_id": normalized_persona,
            "persona_instance_id": persona_instance_id,
            "next_expected": "correct the idempotency key or retry the message",
        }
        mission_chat_emit(args, data)
        return None, 2
    return minted, None
