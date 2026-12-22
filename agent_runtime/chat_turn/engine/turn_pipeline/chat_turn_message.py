"""``mission chat message``: the turn's front door (target, caller, clarify binding, admission).

Separate because it resolves and admits a turn and hands the run to
``chat_turn_commit._mission_chat_commit_turn``.

``_cmd_mission_chat_message`` reads as its steps. Each step returns its result, or raises
``TurnRefused`` once it has emitted a refusal; the entry returns that refusal's exit code.
The steps live in ``chat_turn_anchor`` (the anchor, target, named-root check and relay bind) and
``chat_turn_root`` (the store open and the omitted-session find-or-mint); this module keeps the
entry, the plan run under the chat-root lease and the deferred tail.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine.chat_root_send_queue import ON_THE_SESSION_OWNER
from agent_runtime.chat_turn.engine.chat_turn_presence import ChatTurnPresence
from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState
from agent_runtime.chat_turn.engine.persona_chat_events import mission_chat_emit
from agent_runtime.chat_turn.engine.turn_request import turn_request_of
from agent_runtime.install_roots import session_owner_chats
from agent_runtime.chats import (
    current_chat_session_writer_owner,
    with_chat_session_writer_owner,
)
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats import (
    PersonaChatBusyError,
    persona_chat_root_lease,
)
from .chat_admission import _mission_chat_busy_outcome
from .chat_turn_setup import (
    _mission_chat_lease_provenance,
    _within_admitted_turn,
)
from agent_runtime.vocabulary import display_name_for_profile
from .chat_send_queue import _mission_chat_queue_gate, _wake_queued_send_runner
from .chat_turn_commit import _mission_chat_commit_turn
from .chat_turn_anchor import (
    ResolvedTurn,
    TurnAnchor,
    TurnRefused,
    anchor_turn,
    bind_turn_relay,
    check_explicit_root,
    resolve_turn_target,
)
from .chat_turn_root import establish_omitted_session, open_turn_session_db

__layer__ = "lanes"
__all__ = [
    "_cmd_mission_chat_message",
]


@_within_admitted_turn
@with_chat_session_writer_owner
def _cmd_mission_chat_message(args) -> int:
    # MUTATION: drop this and test_no_route_starts_an_old_engine_turn's message runs beside the owner's.
    if session_owner_chats():
        mission_chat_emit(args, {
            "ok": False, "capability_id": "mission.chat.message", "execution_state": ExecutionState.REJECTED,
            "error_kind": ChatErrorKind.CHAT_ON_SESSION_OWNER, "error": ON_THE_SESSION_OWNER,
            "session_id": getattr(args, "session_id", None)})
        return 2
    anchor = anchor_turn(args)
    try:
        turn = resolve_turn_target(args, anchor)
        session_db, session_db_open_ms = open_turn_session_db(args, turn)
        turn = bind_turn_relay(args, check_explicit_root(args, turn, session_db, anchor))
        if not turn.session_id:
            turn = establish_omitted_session(args, turn, session_db, anchor.peer)
    except TurnRefused as refused:
        return refused.exit_code
    return _run_turn_plan(args, turn, session_db, session_db_open_ms, anchor)


def _run_turn_plan(args, turn: ResolvedTurn, session_db, session_db_open_ms, anchor: TurnAnchor) -> int:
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
        ), independent_chat_scope(session_db, turn.persona_instance_id, session_id), presence.capture():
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
