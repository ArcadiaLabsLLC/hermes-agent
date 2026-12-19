"""Admit a chat message id: never a second turn for an id that may have run, never a recorded id without a receipt."""

from typing import Any

from agent_runtime.chat_turn.engine.chat_turn_reservations import ChatTurnReservationError
from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
from agent_runtime.chat_turn.engine.mission_chat_turns.states import turn_facts, turn_may_have_run
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import journal_has_message
from agent_runtime.chats import existing_chat_session

__layer__ = "lanes"


def refuse_rerun(record: Any) -> None:
    """The ONE never-re-run rule, asked by every lane before an id may start a turn.

    An id whose model call may already have happened never runs again: the answer
    is read off the record's facts (``turn_may_have_run``), not its state, so a
    restart, a repair flip or a dismissal cannot change it. A caller has already
    replayed any reply the id has; what is left is this typed refusal, carrying the
    facts. Sending again means a new id. Callers: RPC admission below, the argv
    lane's prior-attempt answer and its busy-root answer (``hermes_cli`` persona chat).
    """

    if turn_may_have_run(record):
        # MUTATION: return here unconditionally and test_turn_that_may_have_run's argv and RPC resends run a second turn.
        raise ChatTurnReservationError(
            str(ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN),
            "This turn may already have run and no reply was recorded; it never runs again. Send a new message id.",
            data=turn_facts(record),
        )


def require_new_message(root: str, key: str, client_scope: str | None) -> None:
    """Probe native IDs across compression under the caller's admission and request locks."""
    try:
        with existing_chat_session(session_id=root, client_scope=client_scope) as chat:
            lineage = chat.db.lineage
            tip = lineage.resolve_resume_target(root)
            sessions = lineage.resume_lineage_ids(tip)
            if root not in sessions:
                raise ValueError("unverified chat lineage")
            recorded = journal_has_message(root, key) or any(
                chat.db.messages.has_platform_message_id(session, key) for session in sessions
            )
    except Exception as exc:
        raise ChatTurnReservationError("chat_turn_history_unavailable",
                                       "The chat root or its history could not be verified.") from exc
    if recorded:
        refuse_rerun(mission_chat_turn_record(session_id=root, client_message_id=key, read_only=True))
        raise ChatTurnReservationError("chat_turn_receipt_missing",
                                       "This message already exists without an accept receipt.")
