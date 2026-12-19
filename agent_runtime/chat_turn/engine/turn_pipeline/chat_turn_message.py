"""``mission chat message``: the turn's front door (target, caller, clarify binding, admission).

Separate because it resolves and admits a turn and hands the run to
``chat_turn_commit._mission_chat_commit_turn``.

``_cmd_mission_chat_message`` reads as its steps. Each step returns its result, or raises
``_TurnRefused`` once it has emitted a refusal; the entry returns that refusal's exit code.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import time
import uuid
from dataclasses import dataclass, replace
from typing import Any
from agent_runtime.chats import (
    is_canonical_session_persistence,
)
from agent_runtime.chats import resolve_conversation_chat_scope
from agent_runtime.chat_turn.engine.chat_turn_presence import ChatTurnPresence
from agent_runtime.chat_turn.engine.turn_request import turn_request_of
from agent_runtime.chats import (
    current_chat_session_writer_owner,
    with_chat_session_writer_owner,
)
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.running_work import (
    derive_dispatch_title,
    resolve_dispatch_session_decision,
    session_established_payload,
)
from agent_runtime.agents import PersonaInstanceStore, RetiredPersonaInstanceError, resolve_default_chat_session_id_for_instance
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats import (
    PersonaChatBusyError,
    mint_chat_root,
    persona_chat_root_lease,
)
from agent_runtime.chats import ConversationOwnerError, session_client_scope
from agent_runtime.chats import PersonaChatMintError
from agent_runtime.chats import (
    PersonaChatPersistenceError,
    default_persona_session_db as _default_persona_session_db,
    persona_session_db_for,
)
from .chat_admission import (
    _bind_mission_chat_delivery_capability,
    _bundle_cursor_after_plugin_discovery,
    _mission_chat_busy_outcome,
    _mission_chat_lease_provenance,
    _normalize_deferred_thread_policy,
    _registry_probe_rounds,
    _visibility_bundle_builds,
    _within_admitted_turn,
)
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
    publish_persona_chat_send_refused_event,
)
from .chat_request import (
    _mission_chat_caller_refusal,
    _mission_chat_retired_target_refusal,
    _resolve_mission_chat_clarify_binding,
    retired_persona_instance_payload,
)
from agent_runtime.chats import explicit_root_owner
from agent_runtime.agents import display_name_for_profile
from .chat_send_queue import _mission_chat_queue_gate, _wake_queued_send_runner
from .chat_turn_commit import _mission_chat_commit_turn
from .chat_turn_target import (
    _session_target,
    bind_turn,
    caller_instance_pin,
    resolve_turn_instance,
    resolve_turn_persona,
)

__layer__ = "lanes"
__all__ = [
    "_cmd_mission_chat_message",
]


@dataclass(frozen=True)
class _TurnAnchor:
    """What the first statements of the turn fix: its phase marks, caller principal and baselines."""

    phases: Any
    principal: Any
    peer: str | None
    bundle_cursor: Any


@dataclass(frozen=True)
class _ResolvedTurn:
    """The turn's resolved target, carried between steps (``replace`` rewrites a field)."""

    cfg: Any
    persona: Any
    normalized_persona: str
    relay_chain_in: Any
    turn_relay_chain: Any
    relay_deadline: Any
    instance_store: Any
    persona_instance_id: str | None
    session_id: str | None
    stated_session_id: str | None
    clarify_binding: Any
    session_established: Any
    requested_by_session: str
    client_message_id: str


@_within_admitted_turn
@with_chat_session_writer_owner
def _cmd_mission_chat_message(args) -> int:
    anchor = _anchor_turn(args)
    try:
        turn = _resolve_turn_target(args, anchor)
        session_db, session_db_open_ms = _open_turn_session_db(args, turn)
        turn = _bind_turn_relay(args, _check_explicit_root(args, turn, session_db, anchor))
        if not turn.session_id:
            turn = _establish_omitted_session(args, turn, session_db, anchor.peer)
    except _TurnRefused as refused:
        return refused.exit_code
    return _run_turn_plan(args, turn, session_db, session_db_open_ms, anchor)


class _TurnRefused(Exception):
    """A step refused the send and already emitted its refusal; ``exit_code`` is the verb's exit."""

    def __init__(self, exit_code: int) -> None:
        super().__init__(exit_code)
        self.exit_code = exit_code


def _anchor_turn(args) -> _TurnAnchor:
    """The turn's monotonic anchor, its per-turn baselines and the caller's principal bind.

    FIRST statement of the handler, ahead of the capability bind, the config load and every
    resolution, because everything after it is admission cost the operator is waiting through. The
    emitter's own ``ttft_ms`` clock starts far later (after replay checks, the native-history load,
    the turn-context build and the observability row), so on a cold turn it cannot see the profile
    bootstrap; this anchor closes that gap. ``ttft_ms`` keeps its meaning; these phases are a
    superset of it. One ``time.monotonic()`` read; see ``agent_runtime.chat_turn.engine.mission_chat_phases``
    for the honesty contract every mark obeys.

    A peer turn takes the root the dispatcher resolved (an owned root or a fresh mint) and never
    runs the ordinary default selection a second time on this side of the worker handoff.

    The baselines are DELTA near ends, sampled on the turn's own thread before any of its work runs,
    because each counter is thread-cumulative and serve reuses pooled threads: Stage 4's
    ``registry_probe_rounds``; the chat-lane visibility bundle's build count (before the
    turn-context build, where the first bundle lookup happens); and CP-7's moved-component cursor,
    which says WHICH keyed input moved when the counter says a rebuild happened. The per-request
    capability bind follows, so every path after it, refusals included, runs with the truthful
    answer bound.
    """
    from agent_runtime.chat_turn.engine.mission_chat_phases import TurnPhaseMarks
    from agent_runtime.chats import current_chat_principal, require_peer_chat

    turn_phases = TurnPhaseMarks()
    # h-prereq-window: the send_prep_receipt's join key, the one chat_turn_accept_to_anchor carries.
    turn_phases.receipt_turn = getattr(args, "client_message_id", None)
    # Home's ready chat is taken at the send's accept, before the ack (chat_turn._ready_on_first_message).
    principal = current_chat_principal()
    peer = principal.peer_install_id if principal else None
    if principal is not None:
        principal.require_live()
    if peer:
        args.session_id = principal.peer_session_id
        args.new_session = not args.session_id
        if args.session_id:
            require_peer_chat(args.session_id, peer)
    turn_phases.set_baseline("registry_probe_rounds", _registry_probe_rounds())
    turn_phases.set_baseline("visibility_bundle_builds", _visibility_bundle_builds())
    bundle_cursor = _bundle_cursor_after_plugin_discovery()
    _bind_mission_chat_delivery_capability()
    _normalize_deferred_thread_policy(args)
    return _TurnAnchor(phases=turn_phases, principal=principal, peer=peer, bundle_cursor=bundle_cursor)


def _resolve_turn_target(args, anchor: _TurnAnchor) -> _ResolvedTurn:
    """The turn's persona, instance and caller-named thread: ONE instance identity for the turn.

    Steps 1-3 are ``chat_turn_target``'s, the ONE resolver ``agent_chat_send``'s admission asks too
    (RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-…). ``stated_session_id`` is what the CALLER named before
    anything overwrites it, so the settlement can tell "answered in the right thread because they
    named it" from "inherited it"; the retired lease re-entry once forced it onto ``args``.

    CLARIFY CONTINUITY is resolved here, once, after the caller's session id is read and BEFORE the
    target decision, and both consequences are free: a ticket-supplied session flows through the
    EXISTING ``unknown_chat_session`` / ``foreign_chat_session`` guards (a token for another
    instance's thread is refused as foreign with no new guard code), and a bound turn never reaches
    the omitted-session branch, so it never mints, repoints the default-thread pointer or runs the
    pre-mint gate. (It too was once stashed on ``args`` for the retired re-entry, which settled a
    ticket twice.)

    ``session_established`` says how this turn's thread was established, carried in the reply
    envelope; it is decided here for the explicit-session lane and by policy in the omitted-session
    step. No ``policy=`` here: an explicit session id outranks deployment policy, and the resolver
    short-circuits before loading the root config.yaml UNCACHED for a field the
    ``explicit_session_id`` reason never reads.

    ``requested_by_session`` is the sender's chat root for workspace-scoped target resolution (an
    agent relay threads it through; a bare operator CLI send omits it). A generated
    ``client_message_id`` is written back so the serve lane and the turn store agree on it.

    The ambiguous-target guard and the omitted-session target are decided BEFORE the SessionDB open,
    so the open can resolve this instance's chat head (chat-head plan §7.2 decision 5). The target
    projection's reuse ends before authoritative admission and binding.
    """
    from agent_runtime.chat_turn.engine.preparation_reads import InstanceReadEpoch

    cfg = load_agent_runtime_config()
    turn_target, refusal = resolve_turn_persona(args, cfg)
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise _TurnRefused(2)
    normalized_persona, persona = turn_target.normalized_persona, turn_target.persona
    relay_chain_in, turn_relay_chain = turn_target.relay_chain_in, turn_target.turn_relay_chain
    instance_read_epoch = InstanceReadEpoch()
    instance_store = PersonaInstanceStore(preparation_epoch=instance_read_epoch)
    persona_instance_id = caller_instance_pin(args, normalized_persona)
    session_id, persona_instance_id = _session_target(args, persona_instance_id, normalized_persona)
    stated_session_id = session_id
    clarify_binding = _resolve_mission_chat_clarify_binding(
        args, session_id=session_id
    )
    clarify_session_id = (
        safe_assignment_text((clarify_binding or {}).get("bound_session_id"), limit=240)
        if (clarify_binding or {}).get("bound_via") == "clarify_token"
        else ""
    )
    if clarify_session_id:
        session_id = clarify_session_id
        args.session_id = clarify_session_id
    session_established = None
    if session_id:
        session_established = session_established_payload(
            resolve_dispatch_session_decision(
                clarify_session_id=clarify_session_id or None, session_id=session_id
            ),
            fresh=False,
            predecessor_session_id=None,
        )
    requested_by_session = safe_assignment_text(
        getattr(args, "requested_by_session", None), limit=200
    )
    client_message_id = safe_assignment_text(
        getattr(args, "client_message_id", None), limit=200
    ) or f"agent-chat-send-{uuid.uuid4().hex[:12]}"
    args.client_message_id = client_message_id
    persona_instance_id, refusal = resolve_turn_instance(
        instance_store=instance_store,
        normalized_persona=normalized_persona,
        raw_persona_id=getattr(args, "persona_id", None),
        persona_instance_id=persona_instance_id,
        session_id=session_id,
        relay_chain=turn_relay_chain,
        requested_by_session=requested_by_session,
        instance_read_epoch=instance_read_epoch,
        relay_chain_in=relay_chain_in,
        place=True,
    )
    instance_read_epoch.close()
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise _TurnRefused(2)
    return _ResolvedTurn(
        cfg=cfg, persona=persona, normalized_persona=normalized_persona,
        relay_chain_in=relay_chain_in, turn_relay_chain=turn_relay_chain,
        relay_deadline=turn_target.relay_deadline, instance_store=instance_store,
        persona_instance_id=persona_instance_id, session_id=session_id,
        stated_session_id=stated_session_id, clarify_binding=clarify_binding,
        session_established=session_established, requested_by_session=requested_by_session,
        client_message_id=client_message_id,
    )


def _open_turn_session_db(args, turn: _ResolvedTurn):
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
        raise _TurnRefused(2)
    _session_db_open_ms = max(
        0, int((time.monotonic() - _session_db_open_started) * 1000)
    )
    return session_db, _session_db_open_ms


def _check_explicit_root(args, turn: _ResolvedTurn, session_db, anchor: _TurnAnchor) -> _ResolvedTurn:
    """An explicitly named root must exist, belong to the peer that named it and be owned by the target.

    Unknown and foreign roots are pre-lease refusals, durably recorded the same way ``chat_busy``
    is (``publish_persona_chat_send_refused_event``'s docstring): the send never reaches the lease,
    so the event is the only trace it leaves. Ownership is the chats feature's rule
    (``explicit_root_owner``); the turn adopts the owner it returns as its one instance identity.
    """
    from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState

    session_id, peer = turn.session_id, anchor.peer
    if (
        session_id
        and is_canonical_session_persistence(session_db)
        and session_record_row(session_db, session_id) is None
    ):
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.REJECTED,
            "error_kind": ChatErrorKind.UNKNOWN_CHAT_SESSION,
            "error": f"unknown explicit persona chat root: {session_id}",
            "session_id": session_id,
            "next_expected": "open a server-minted chat root before sending",
        }
        _publish_pre_lease_refusal(turn, session_id, ChatErrorKind.UNKNOWN_CHAT_SESSION)
        mission_chat_emit(args, data)
        raise _TurnRefused(2)
    if peer and session_id:
        from agent_runtime.chats import require_peer_owner

        if session_id != anchor.principal.peer_session_id:
            raise ConversationOwnerError("foreign_session")
        require_peer_owner(session_record_row(session_db, session_id), peer)
    if not (session_id and is_canonical_session_persistence(session_db)):
        return turn
    owner = explicit_root_owner(
        session_db, session_id, instance_store=turn.instance_store,
        persona_instance_id=turn.persona_instance_id, persona_id=turn.normalized_persona,
    )
    if owner is None:
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.REJECTED,
            "error_kind": ChatErrorKind.FOREIGN_CHAT_SESSION,
            "error": f"explicit chat root is not owned by the target instance: {session_id}",
            "session_id": session_id,
            "persona_instance_id": turn.persona_instance_id or None,
            "next_expected": "use the server-minted root returned for this exact persona instance",
        }
        _publish_pre_lease_refusal(turn, session_id, ChatErrorKind.FOREIGN_CHAT_SESSION)
        mission_chat_emit(args, data)
        raise _TurnRefused(2)
    return replace(turn, persona_instance_id=owner)


def _publish_pre_lease_refusal(turn: _ResolvedTurn, session_id, error_kind) -> None:
    publish_persona_chat_send_refused_event(
        session_id=session_id,
        client_message_id=turn.client_message_id,
        persona_id=turn.normalized_persona,
        persona_instance_id=turn.persona_instance_id,
        error_kind=error_kind,
    )


def _bind_turn_relay(args, turn: _ResolvedTurn) -> _ResolvedTurn:
    """``bind_turn``'s relay chain for the resolved instance; refused after its refusal."""
    turn_relay_chain, refusal = bind_turn(
        relay_chain_in=turn.relay_chain_in, turn_relay_chain=turn.turn_relay_chain,
        persona_instance_id=turn.persona_instance_id, normalized_persona=turn.normalized_persona,
    )
    if refusal is not None:
        mission_chat_emit(args, refusal)
        raise _TurnRefused(2)
    return replace(turn, turn_relay_chain=turn_relay_chain)


def _establish_omitted_session(args, turn: _ResolvedTurn, session_db, peer) -> _ResolvedTurn:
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
                _publish_pre_lease_refusal(turn, turn.session_id, ChatErrorKind.RETIRED_PERSONA_INSTANCE)
            mission_chat_emit(args, premint_refusal)
            raise _TurnRefused(2)
        minted, refused = _mint_send_root(
            args, instance_store=turn.instance_store, session_db=session_db,
            normalized_persona=normalized_persona, persona_instance_id=persona_instance_id,
            client_message_id=turn.client_message_id, session_id=turn.session_id,
            mint_title=_mint_title(args, turn, dispatch_decision),
            existing_root=existing_root, requested_by_session=turn.requested_by_session, peer=peer,
        )
        if refused is not None:
            raise _TurnRefused(refused)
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


def _mint_title(args, turn: _ResolvedTurn, dispatch_decision) -> str:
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


def _run_turn_plan(args, turn: _ResolvedTurn, session_db, session_db_open_ms, anchor: _TurnAnchor) -> int:
    """plan → commit: everything before RESOLVED this turn; this WRITES it, once, under the chat-root lease.

    (The boundary was once a self-call re-entered under ``with lease:``; the split retired the
    double resolution, its three durable writes and the ``args._*`` phase smuggling together.)

    The lease covers the WRITES and nothing else: post-emit decoration (the auxiliary-LLM auto-title
    and its metadata event) is packaged into ``deferred`` and run after the ``with`` exits; see
    ``MissionChatDeferredFinalization`` for the 2026-08-09 46-second title tail that refused the
    next message ``chat_busy``. C1h-bis: the turn's stream START is issued inside the commit, right
    after the write-ahead record; END rides the ``finally``, the one place every exit of the commit
    passes, after every write (``publish_ended`` is a fail-safe no-op unless START appended; see
    ``chat_turn_presence``). Sends already waiting on this root keep arrival order
    (``chat_send_queue``). Lease provenance is decided in ONE place
    (``_mission_chat_lease_provenance``). A busy root is four answers, not one, depending on whether
    the lease holder IS this message (``_mission_chat_busy_outcome``). Once the lease is released a
    slow or failing deferred step delays nobody's next send, and ``run_once`` never raises: the exit
    code is already decided.
    """
    from agent_runtime.chat_turn.engine.mission_chat_finalization import MissionChatDeferredFinalization
    from agent_runtime.chat_turn.engine.mission_chat_turn_plan import MissionChatTurnPlan

    session_id, client_message_id = turn.session_id, turn.client_message_id
    display_name = (
        safe_assignment_text(getattr(turn.persona, "display_name", None), limit=120)
        or display_name_for_profile(turn.normalized_persona)
    )
    plan = MissionChatTurnPlan(
        args=args,
        cfg=turn.cfg,
        session_db=session_db,
        instance_store=turn.instance_store,
        persona=turn.persona,
        normalized_persona=turn.normalized_persona,
        persona_instance_id=turn.persona_instance_id,
        display_name=display_name,
        session_id=session_id,
        client_message_id=client_message_id,
        session_established=turn.session_established,
        clarify_binding=turn.clarify_binding,
        stated_session_id=turn.stated_session_id,
        requested_by_session=turn.requested_by_session,
        turn_relay_chain=turn.turn_relay_chain,
        relay_chain_in=turn.relay_chain_in,
        relay_deadline=turn.relay_deadline,
        phases=anchor.phases,
        session_db_open_ms=session_db_open_ms,
        bundle_key_material_cursor=anchor.bundle_cursor,
    )
    deferred = MissionChatDeferredFinalization()
    presence = ChatTurnPresence()
    queued_code = _mission_chat_queue_gate(args, session_id=session_id, client_message_id=client_message_id)
    if queued_code is not None:
        return queued_code
    try:
        from agent_runtime.chats import independent_chat_scope

        lease_owner_id, lease_observer_kind = _mission_chat_lease_provenance(args)
        with persona_chat_root_lease(
            session_id,
            owner_id=safe_assignment_token(lease_owner_id),
            observer_kind=lease_observer_kind,
        ), independent_chat_scope(session_db, turn.persona_instance_id, session_id):
            exit_code = _mission_chat_commit_turn(plan, deferred, presence)
    except PersonaChatBusyError as exc:
        return _mission_chat_busy_outcome(
            args=args,
            session_db=session_db,
            session_id=session_id,
            client_message_id=client_message_id,
            normalized_persona=turn.normalized_persona,
            persona_instance_id=turn.persona_instance_id,
            session_established=turn.session_established,
            exc=exc,
        )
    finally:
        presence.publish_ended()
    _run_deferred_tail(deferred, turn_request_of(args), session_db=session_db)
    return exit_code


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




def _run_deferred_tail(deferred, request, *, session_db=None) -> None:
    """Run the turn's deferred tail without holding the method-lane answer.

    Past the lease is not past the ANSWER: on the method lane the Launcher's
    turn settles when the verb returns, so a tail run inline held the typing
    bubble up for the whole title RTT (2026-10-05, 1.3–1.8 s per titled turn).
    A serve-dispatched turn hands the tail to its own thread and returns; a
    one-shot CLI turn has no answer to hold and runs it inline. *request* is the turn's
    ``TurnRequest``: served means serve-dispatched."""

    # The lease is released: a send queued behind this turn may run now (the
    # queued-send runner also ticks on its own).
    _wake_queued_send_runner()
    owner = current_chat_session_writer_owner()
    if owner is not None:
        owner.transfer_to(deferred, session_db)
    try:
        if request.served:
            deferred.run_off_path()
        else:
            deferred.run_once()
    finally:
        # Dispatch failure/cancellation before the holder hands off still owns
        # its reference. An already-running child owns its own cleanup instead.
        deferred.cancel()
