"""``runtime.chat.clarify.dismiss`` — the operator closes an agent's question without answering it.

An agent-chat ``clarify`` ends its turn and leaves its question on that turn's journal record; until this verb only
the next operator turn in that chat moved past it, so a question the operator did not want to answer kept its
chat "waiting for your answer". Dismissing writes ``clarify.dismissed_at`` onto the asking turn's record (the
journal's own metadata write), so every reader of "is a question waiting"
(:mod:`agent_runtime.chat_turn.engine.clarify_waiting`) stops naming it, and the agent's next turn in that chat reads
one line saying so (``clarify_waiting.dismissal_note``, on the turn's volatile tail).

The ``clarify_token`` is the asking turn's ``client_message_id``. Idempotent: a question already dismissed,
already answered (a later turn is the chat's newest) or unknown answers ``ok`` with its ``outcome`` and changes
nothing. A question asked in another chat is refused ``foreign_chat_session``, and a scoped caller dismisses
only in a chat its scope owns.
"""

from __future__ import annotations

import logging
from typing import Any

__layer__ = "lanes"
__all__ = ["CLARIFY_DISMISS_CAPABILITY", "dismiss_clarify_question"]

logger = logging.getLogger(__name__)

CLARIFY_DISMISS_CAPABILITY = "mission.chat.clarify.dismiss"

#: What each idempotent outcome tells the caller, beside the outcomes so a new one ships with one.
_NEXT_EXPECTED = {
    "dismissed": "the chat no longer waits for an answer; the agent's next turn here is told",
    "already_dismissed": "nothing to do; the question was already dismissed",
    "already_answered": "nothing to do; a turn in this chat already answered the question",
    "unknown_ticket": "nothing to do; no question with this token is waiting",
}


def _refusal(error_kind: str, error: str, **fields: Any) -> dict:
    return {"ok": False, "capability_id": CLARIFY_DISMISS_CAPABILITY, "error_kind": error_kind,
            "error": error, **fields}


#: The ``persona_chat.metadata_updated`` change a dismissal appends. It moves only the chat's own
#: history row (its ``clarify_token`` clears, and its waiting-question pin with it), so the stream
#: ships it as that root's ``persona_chat_turn`` overlay (``stream.frames._TURN_METADATA_CHANGE_KINDS``).
CHANGE_KIND_CLARIFY_DISMISSED = "clarify_dismissed"


def _publish_question_dismissed(session: str, record: dict) -> bool:
    """Tell the stream the chat stopped waiting, so the agent list's row clears in place
    (RT-FU-THE-AGENT-LIST-SAYS-WHICH-CHATS-WAIT-FOR-YOUR-ANSWER). Fail-safe: the dismissal is
    already durable; a lost notice leaves the flag until the next turn or core."""
    from hermes_time import now

    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    try:
        EventLog().append(Event(
            type="persona_chat.metadata_updated", task_id=None, run_id=None,
            persona_id=record.get("persona_id") or None, ts=now(),
            payload={"persona_instance_id": record.get("persona_instance_id"), "root_chat_session_id": session,
                     "change_kind": CHANGE_KIND_CLARIFY_DISMISSED},
            session_id=session,
        ))
    except Exception:
        logger.warning("clarify_dismiss: the stream notice for %s was not appended", session, exc_info=True)
        return False
    return True


def dismiss_clarify_question(*, session_id: Any, clarify_token: Any, client_scope: Any = None) -> dict:
    """The verb's row. Refusals (``error_kind``): ``invalid_request``, ``foreign_chat_session``
    (the question belongs to another chat, or the chat to another ``client_scope``),
    ``clarify_store_unavailable`` (the journal write failed). Success carries ``outcome``: ``dismissed``,
    ``already_dismissed``, ``already_answered`` or ``unknown_ticket``."""
    from agent_runtime.chats.sessions.conversation_access import validate_conversation_access
    from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError
    from agent_runtime.chat_turn import dismiss_clarify_turn
    from agent_runtime.chats import ChatActivity, tell_chat_activity
    from agent_runtime.vocabulary import safe_assignment_text

    session = safe_assignment_text(session_id, limit=240)
    token = safe_assignment_text(clarify_token, limit=240)

    def foreign_scope() -> str | None:
        if client_scope is None:
            return None
        try:
            # MUTATION: skip this check and test_a_scoped_caller_cannot_dismiss_in_another_scopes_chat reddens.
            validate_conversation_access({"session_id": session, "client_scope": client_scope})
        except ConversationOwnerError as exc:
            return exc.reason or "foreign_client_scope"
        return None

    outcome, question = dismiss_clarify_turn(session, token, authorize=foreign_scope)
    if outcome not in _NEXT_EXPECTED:  # a refusal: its error_kind
        detail = dict(question or {})
        return _refusal(outcome, detail.pop("error"), session_id=session,
                        **({} if outcome == "invalid_request" else {"clarify_token": token}), **detail)
    logger.info("clarify_dismiss session=%s token=%s outcome=%s", session, token, outcome)
    if outcome == "dismissed":
        _publish_question_dismissed(session, question or {})
        tell_chat_activity(session, ChatActivity.ANSWERED, (question or {}).get("persona_instance_id"))
    return {
        "ok": True,
        "capability_id": CLARIFY_DISMISS_CAPABILITY,
        "outcome": outcome,
        "dismissed": outcome == "dismissed",
        "session_id": session,
        "clarify_token": token,
        "state": {"dismissed": "dismissed", "already_dismissed": "dismissed", "already_answered": "answered"}.get(outcome),
        "dismissed_at": (question or {}).get("dismissed_at"),
        "next_expected": _NEXT_EXPECTED[outcome],
    }
