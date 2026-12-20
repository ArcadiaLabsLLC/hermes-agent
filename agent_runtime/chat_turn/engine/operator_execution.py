"""Execution-scoped control through the existing operator admission receipt."""
from __future__ import annotations

from contextlib import contextmanager

from agent_runtime.chat_turn.engine.chat_observation_policy import chat_observation_guidance
from agent_runtime.chat_turn.engine.chat_verb_names import CHAT_MESSAGE_METHOD
from agent_runtime.chat_turn.engine.chat_turn_reservations import ChatTurnReservationError, STATE_SETTLED, read_chat_turn_receipt, reserve_chat_turn
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record, mission_chat_turn_records
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY
from agent_runtime.chat_turn.engine.mission_chat_turn_timing import turn_timing_block
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.chat_turn.record.turn_outcome import turn_outcome_block
from agent_runtime.chat_turn.engine.mission_chat_turns.states import TERMINAL_TURN_STATES, TURN_STATE_INTERRUPTED, turn_facts

__layer__ = "lanes"


@contextmanager
def operator_execution_reservation(session_id: str, turn_id: str):
    """Join a resolved session to its immutable admission using journal evidence.

    A send without session_id is admitted under its instance (or persona),
    before the worker resolves its root. Never rewrite that replay scope or
    infer execution ownership from the instance's current default pointer.
    """
    key = str(turn_id or "").strip()
    receipt = read_chat_turn_receipt(key)
    scope = session_id
    if receipt is not None and receipt.session_scope != session_id:
        journal = mission_chat_turn_record(session_id=session_id, client_message_id=key)
        if journal is None:
            raise ChatTurnReservationError("execution_scope_unresolved",
                                           "This turn has not resolved this conversation yet.")
        instance_id = journal.get("persona_instance_id")
        scopes = {instance_id} if instance_id else set()
        if instance_id and receipt.session_scope.startswith("persona:"):
            instance = PersonaInstanceStore().get(instance_id)
            if instance.id == instance_id:
                scopes.add(f"persona:{instance.persona_id}")
        if journal.get("root_chat_session_id") != session_id or receipt.session_scope not in scopes:
            raise ChatTurnReservationError("turn_request_conflict",
                                           "This turn was admitted for a different chat target.")
        scope = receipt.session_scope
    with reserve_chat_turn(turn_request_id=turn_id, verb=CHAT_MESSAGE_METHOD,
                           session_scope=scope, accepting=False) as reservation:
        yield reservation


def execution_status(session_id: str, turn_id: str, *, stop: bool = False, origin_for=None) -> dict:
    with operator_execution_reservation(session_id, turn_id) as reservation:
        if stop and reservation.record.is_new:
            raise ChatTurnReservationError("execution_not_admitted", "This turn has no admission receipt.")
        if stop:
            reservation.request_stop()
        receipt = reservation.record
    journal = mission_chat_turn_record(session_id=session_id, client_message_id=turn_id,
                                       **({"origin_for": origin_for} if origin_for else {}))
    exact = journal if journal and journal.get("client_message_id") == turn_id else None
    if journal is None and receipt.is_new:
        journal = _journal_by_turn_id(session_id, turn_id)
    state = (journal or {}).get("state")
    if state in TERMINAL_TURN_STATES:
        outcome = "stopped" if state == TURN_STATE_INTERRUPTED else "finished"
    elif journal is None and receipt.state == STATE_SETTLED:
        outcome = "stopped" if receipt.exit_code == 130 else "finished"
    else:
        outcome = "stop_requested" if receipt.stop_requested or _run_pass_stopping(session_id, turn_id) else "unsettled"
    timing = left_behind = None
    if (not receipt.is_new and journal is not None
            and journal.get("client_message_id") == str(turn_id).strip()
            and journal.get("turn_id") == safe_assignment_token(turn_id)
            and journal.get("root_chat_session_id") == session_id):
        timing = turn_timing_block(
            phases=journal.get(TURN_PHASES_KEY), profile_timing=journal.get("profile_timing")
        )
        left_behind = turn_outcome_block(journal)
    return {"turn_request_id": turn_id, "outcome": outcome,
            "receipt_state": "not_recorded" if receipt.is_new else receipt.state,
            "journal_state": exact.get("state") if exact else None,
            # What the turn got to, off its own record: the same facts a resend refusal carries.
            **(turn_facts(exact) if exact and exact.get("state") == TURN_STATE_INTERRUPTED else {}),
            **({"origin": exact["origin"], "reply_row_id": exact["native_assistant_message_id"]}
               if exact and exact.get("origin") and not receipt.is_new else {}),
            **({"timing": timing} if timing is not None else {}),
            **({"left_behind": left_behind} if left_behind is not None else {}),
            "admitted": not receipt.is_new, "stop_requested": receipt.stop_requested,
            **chat_observation_guidance(terminal=outcome in {"stopped", "finished"})}


def _run_pass_stopping(session_id: str, turn_id: str) -> bool:
    """The turn is a pass of an until-done Work run that has been told to stop (it holds no receipt to say so)."""

    from agent_runtime.chat_turn.engine.run_pass_hooks import run_pass_stopping

    return run_pass_stopping(session_id, str(turn_id or ""))


def _journal_by_turn_id(session_id: str, turn_id: str) -> dict | None:
    """The journal record of a turn named by its TURN id (the running-work row's spelling), else None.

    A turn the runtime started has no admission receipt, and the console names it by its running-work
    row (``chat_turn:<turn id>``): the client message id with every ``:`` spelled ``_``. Only that
    spelling is looked for here, and only for a turn with no receipt.
    """

    token = safe_assignment_token(turn_id)
    if not token:
        return None
    matches = [record for record in mission_chat_turn_records(session_id=session_id)
               if record.get("turn_id") == token]
    # A runtime-started helper may have only a running-work token. An admitted
    # send has an exact key and must never answer a different key's status.
    if len(matches) == 1 and not read_chat_turn_receipt(matches[0]["client_message_id"]):
        return matches[0]
    return None
