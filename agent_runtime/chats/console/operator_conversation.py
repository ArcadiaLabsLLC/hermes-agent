"""Exact operator-chat attachment; existing stores remain authoritative."""
from __future__ import annotations

from typing import Any

from agent_runtime.install_roots import paths
from agent_runtime.devices import read_install_identity
from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance
from agent_runtime.chats.sessions.persona_chat_history.messages import existing_persona_chat_messages
from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chat_turn import INFLIGHT_TURN_STATES, SETTLING_TURN_STATES
from agent_runtime.chat_turn import waiting_clarify_question, waiting_clarify_ticket
from agent_runtime.workspaces import effective_workspace_id
from agent_runtime.chat_turn import unsettled_chat_receipts
from agent_runtime.chat_turn import execution_status, operator_execution_reservation
from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
from agent_runtime.running_work import session_belongs_to_chat_lane
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, request_client_scope

__layer__ = "lanes"


class OperatorConversationRefused(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def exact_operator_target(params: dict[str, Any]):
    """Resolve an explicit reference without selecting, minting or rebinding."""
    try:
        request_client_scope(params)
    except ConversationOwnerError as exc:
        raise OperatorConversationRefused(exc.reason) from exc
    keys = ("install_id", "persona_id", "persona_instance_id", "session_id")
    if any(not isinstance(params.get(key), str) or not params[key].strip() for key in keys):
        raise OperatorConversationRefused("conversation_identity_required")
    for key in ("workspace_id", "persona_instance_id"):
        if key == "workspace_id" and params.get(key) is None:
            continue
        if safe_assignment_token(params[key]) != params[key]:
            raise OperatorConversationRefused("conversation_identity_invalid")
    if read_install_identity(paths.store_root()).install_id != params["install_id"]:
        raise OperatorConversationRefused("installation_changed")
    store = PersonaInstanceStore()
    instance = store.get(params["persona_instance_id"])
    if instance.id != params["persona_instance_id"] or instance.persona_id != params["persona_id"]:
        raise OperatorConversationRefused("agent_changed")
    if effective_workspace_id(instance, active_workspace_id=None) != params.get("workspace_id"):
        raise OperatorConversationRefused("workspace_changed")
    if store.retired_instance_archive_path(instance.id, persona_id=instance.persona_id) is not None:
        raise OperatorConversationRefused("agent_retired")
    default = resolve_default_chat_session_id_for_instance(
        store, persona_id=instance.persona_id, persona_instance_id=instance.id)
    if not session_belongs_to_chat_lane(params["session_id"], handle=instance.id, default_session=default):
        raise OperatorConversationRefused("foreign_session")
    return instance


def read_operator_conversation(params: dict[str, Any], *, can_interrupt: bool = False) -> dict[str, Any]:
    instance = exact_operator_target(params)
    session = params["session_id"]
    history = existing_persona_chat_messages(session_id=session, before=params.get("before"),
                                             client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    origin_for = _reader(params, history)
    turns = mission_chat_turn_records(session_id=session)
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
