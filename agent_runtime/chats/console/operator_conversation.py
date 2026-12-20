"""Exact operator-chat attachment; existing stores remain authoritative."""
from __future__ import annotations

from typing import Any

from agent_runtime.chats.sessions.persona_chat_history.messages import existing_persona_chat_messages
from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chat_turn import INFLIGHT_TURN_STATES, SETTLING_TURN_STATES
from agent_runtime.chat_turn import waiting_clarify_question, waiting_clarify_ticket
from agent_runtime.chat_turn import unsettled_chat_receipts
from agent_runtime.chat_turn import execution_status, operator_execution_reservation
from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
from agent_runtime.chats.sessions.operator_session_access import OperatorConversationRefused, exact_operator_target

__layer__ = "lanes"


def read_operator_conversation(params: dict[str, Any], *, can_interrupt: bool = False) -> dict[str, Any]:
    instance = exact_operator_target(params)
    session = params["session_id"]
    history = existing_persona_chat_messages(session_id=session, before=params.get("before"),
                                             client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    origin_for = _reader(params, history)
    from agent_runtime.chats.sessions.persona_chat_history.markers import dead_turns_read_as_interrupted

    turns = dead_turns_read_as_interrupted(session, mission_chat_turn_records(session_id=session))
    active = [turn for turn in turns if turn["state"] in INFLIGHT_TURN_STATES | SETTLING_TURN_STATES]
    ticket = waiting_clarify_ticket(session)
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


def _reader(params, history):
    scope = params.get("client_scope")
    if scope and scope == history.get("client_scope"):
        return params["install_id"], scope, params["session_id"]
    return None


def operator_conversation_status(params):
    from agent_runtime.chats.sessions.chat_activity import reserve_chat_read_revision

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
