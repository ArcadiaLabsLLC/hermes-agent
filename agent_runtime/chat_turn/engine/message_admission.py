"""Check a named chat for an earlier send before accepting a message without a receipt."""

from agent_runtime.chat_turn.engine.chat_turn_reservations import ChatTurnReservationError
from agent_runtime.chat_turn.engine.mission_chat_turns.storage import journal_has_message
from agent_runtime.chats import existing_chat_session

__layer__ = "lanes"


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
        raise ChatTurnReservationError("chat_turn_receipt_missing",
                                       "This message already exists without an accept receipt.")
