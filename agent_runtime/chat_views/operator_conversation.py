"""Exact operator-chat attachment; existing stores remain authoritative."""
from __future__ import annotations

from typing import Any

from agent_runtime.chats import existing_persona_chat_messages
from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chat_turn import INFLIGHT_TURN_STATES, TURN_STATE_EXECUTING
from agent_runtime.chat_turn import waiting_clarify_question, waiting_clarify_ticket
from agent_runtime.chat_turn import unsettled_chat_receipts
from agent_runtime.chat_turn import execution_status, operator_execution_reservation
from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
from agent_runtime.chats import OperatorConversationRefused, exact_operator_target
from agent_runtime.install_roots import session_owner_chats

__layer__ = "lanes"

#: The session owner runs but does not answer (running work's word for it): what runs and what waits is not known.
_OWNER_SILENT = "session_owner_silent"


def read_operator_conversation(params: dict[str, Any], *, can_interrupt: bool = False) -> dict[str, Any]:
    instance = exact_operator_target(params)
    session = params["session_id"]
    history = existing_persona_chat_messages(session_id=session, before=params.get("before"),
                                             client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    origin_for = _reader(params, history)
    turns = mission_chat_turn_records(session_id=session)
    active = [turn for turn in turns if turn["state"] in INFLIGHT_TURN_STATES]
    try:
        ticket = waiting_clarify_ticket(session)
    except OSError as exc:
        # MUTATION: answer None and a chat whose question nobody could read opens as one that waits for nothing.
        raise OperatorConversationRefused(_OWNER_SILENT) from exc
    requested = params.get("turn_request_id")
    receipt = None
    if requested is not None:
        with operator_execution_reservation(session, requested) as reservation:
            receipt = reservation.record.state
    recorded = any(turn["client_message_id"] == requested for turn in turns)
    journal_ids = {turn["client_message_id"] for turn in turns}
    queued = [record.ack["turn_request_id"] for record in unsettled_chat_receipts(session)
              if record.verb == CHAT_MESSAGE_METHOD and record.ack["turn_request_id"] not in journal_ids]
    execution_ids = list(dict.fromkeys([turn["client_message_id"] for turn in active] + queued))
    if session_owner_chats():
        # MUTATION: leave the records' turns and test_a_chats_card's chat never says it works.
        active, execution_ids = _on_the_owner(session), []  # nothing the old records leave open runs any more
    return {
        **history,
        "install_id": params["install_id"],
        "workspace_id": params.get("workspace_id"),
        "persona_id": instance.persona_id,
        "persona_instance_id": instance.id,
        "display_name": instance.display_name,
        "active_turns": active,
        "clarify_token": ticket.get("clarify_token") if ticket else None,
        # The waiting question itself, so a chat opened after a turn no client waited on asked it
        # shows its answer card (RT-FU-A-QUESTION-ASKED-IN-A-BACKGROUND-TURN-IS-NAMED-BY-THE-CHAT-READ).
        "clarify": waiting_clarify_question(ticket),
        "delivery_observed": recorded or receipt == "settled",
        "delivery_pending": receipt == "accepted" and not recorded,
        "executions": [execution_status(session, key) for key in execution_ids],
        "requested_execution": execution_status(session, requested, origin_for=origin_for) if requested else None,
        "can_interrupt": can_interrupt,
        "capabilities": {"skills": True, "settings": True, "models": True},
    }


def _on_the_owner(session: str) -> list[dict[str, Any]]:
    """The chat's running turn on the session owner, as an ``active_turns`` row; its words so far are the viewer's."""
    from agent_runtime.running_work import owner_turns
    from agent_runtime.vocabulary import iso_timestamp

    turns, answered = owner_turns()
    if not answered:
        raise OperatorConversationRefused(_OWNER_SILENT)
    return [{"client_message_id": turn.submission_id or turn.turn_id, "turn_id": turn.turn_id, "session_id": session,
             "state": TURN_STATE_EXECUTING, "started_at": iso_timestamp(turn.started), "elements": []}
            for turn in turns if turn.session_id == session]


def _reader(params, history):
    scope = params.get("client_scope")
    if scope and scope == history.get("client_scope"):
        return params["install_id"], scope, params["session_id"]
    return None


def operator_conversation_status(params):
    from agent_runtime.chats import reserve_chat_read_revision

    revision = reserve_chat_read_revision()
    history = validate_operator_conversation(params)
    status = execution_status(params["session_id"], params.get("turn_request_id"),
                              origin_for=_reader(params, history))
    return {**status, "read_revision": revision}


def validate_operator_conversation(params: dict[str, Any]) -> dict:
    """Control-path validation must not scan transcript or admission history."""
    exact_operator_target(params)
    history = existing_persona_chat_messages(session_id=params["session_id"], check_only=True,
                                             client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    return history
