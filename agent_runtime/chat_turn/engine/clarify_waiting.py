"""Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-STILL-WAITS-FOR-YOUR-ANSWER).

A clarify ticket is settled by the next turn that lands in its own chat
(``hermes_cli/harness_parts/persona/chat_request.py::_settle_mission_chat_clarify_binding``),
so an open ticket is always its chat's newest turn. It was never settled when the operator moved
on in ANOTHER chat with the same agent: seen 2026-11-20, a lead's question asked at 13:14 in one
chat kept Home's "Waiting for your answer" (and every idle check of that chat) six hours after the
owner started a new chat with that agent at 15:30 and worked there.

The rule, read off the runtime's own records and never written: a question has been moved past
when its agent's current chat (``default_chat_session_id``, repointed by every committed turn) is
another chat where a turn somebody sent started after the question was asked. A turn the runtime
delivered there on its own (an agent request's answer, a background completion) is not the operator moving
on, so it does not count. The ticket stays open on disk
(answering it still binds); it stops being reported as waiting. Every reader of "is a question
waiting in this chat" asks :func:`waiting_clarify_ticket`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

__layer__ = "stores"
__all__ = ["clarify_question_moved_past", "waiting_clarify_question", "waiting_clarify_ticket"]

#: Turn ids the runtime mints for what it delivers into a chat by itself:
#: ``dispatch_store.delivery_client_message_id`` and the background-completion
#: drain (``dispatch_delivery/completions.py``).
_RUNTIME_DELIVERED = ("dispatch-delivery-", "bg-completion-")


def waiting_clarify_ticket(chat_session_id: str | None) -> dict[str, Any] | None:
    """The chat's open ticket while its question still waits, else None."""

    from agent_runtime.persona_chat_continuity.clarify_tickets import PersonaChatClarifyTicketStore

    ticket = PersonaChatClarifyTicketStore().open_ticket_for_session(chat_session_id)
    if ticket is None or clarify_question_moved_past(ticket):
        return None
    return ticket


def waiting_clarify_question(ticket: dict[str, Any] | None) -> dict[str, Any] | None:
    """The waiting question a chat read names: ``{clarify_token, question, choices}``, else None.

    The ticket holds the question since RT-FU-A-QUESTION-ASKED-IN-A-BACKGROUND-TURN-IS-NAMED-BY-THE-CHAT-READ;
    a ticket minted before holds only its asking turn, whose journal record keeps the question in
    ``auxiliary_result.clarify``. A question asked in a turn no client waited on (an agent request's reply the
    runtime delivered) reaches its chat only through this read. No question text, nothing named: a
    bare token stays the read's ``clarify_token`` alone."""

    if not ticket or not ticket.get("clarify_token"):
        return None
    question, choices = ticket.get("question"), ticket.get("choices")
    if not isinstance(question, str) or not question.strip():
        question, choices = _asking_turn_question(ticket)
    if not question:
        return None
    return {"clarify_token": ticket["clarify_token"], "question": question,
            "choices": [choice for choice in (choices or []) if isinstance(choice, str)]}


def _asking_turn_question(ticket: dict[str, Any]) -> tuple[str | None, list[str]]:
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record

    session = str(ticket.get("chat_session_id") or "")
    for key in dict.fromkeys((ticket.get("asked_by_client_message_id"), ticket.get("asked_turn_id"))):
        record = mission_chat_turn_record(session_id=session, client_message_id=key) if key else None
        clarify = ((record or {}).get("auxiliary_result") or {}).get("clarify")
        if isinstance(clarify, dict) and clarify.get("question"):
            return clarify["question"], list(clarify.get("choices") or [])
    return None, []


def clarify_question_moved_past(ticket: dict[str, Any]) -> bool:
    """True when the ticket's agent has since run a turn in another, now current, chat. Fail-safe:
    a record that cannot be read leaves the question waiting."""

    try:
        asked = float(ticket.get("created_at") or 0.0)
        instance_id = str(ticket.get("persona_instance_id") or "")
        if not asked or not instance_id:
            return False
        from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_records
        from agent_runtime.agents import PersonaInstanceStore

        current = str(PersonaInstanceStore().get(instance_id).default_chat_session_id or "")
        if not current or current == str(ticket.get("chat_session_id") or ""):
            return False
        # The journal's own order key: a turn's start, else its settle time (``mission_chat_turn_records``).
        return any(_stamp_seconds(turn.get("started_at") or turn.get("updated_at")) > asked
                   and not str(turn.get("client_message_id") or "").startswith(_RUNTIME_DELIVERED)
                   for turn in mission_chat_turn_records(session_id=current))
    except Exception:
        return False


def _stamp_seconds(stamp: Any) -> float:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError:
        return 0.0
