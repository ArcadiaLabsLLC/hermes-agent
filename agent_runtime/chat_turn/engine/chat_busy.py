"""Whether a chat may have a turn in it: what a change to the chat (its history, model, approvals) asks first."""

from __future__ import annotations

from collections.abc import Collection

__layer__ = "stores"
__all__ = ["chat_may_be_busy"]


def chat_may_be_busy(session_id: str, *, scopes: Collection[str] = (), peer_prefix: str | None = None) -> bool:
    """With chats on the session owner, the owner alone says. Without, the turn records do: a turn in flight, a send
    accepted for the chat (or for one of ``scopes``) and not settled, a question that waits."""

    from agent_runtime.chat_turn.engine.chat_turn_reservations import unsettled_chat_receipts
    from agent_runtime.chat_turn.engine.clarify_waiting import waiting_clarify_ticket
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_records
    from agent_runtime.chat_turn.engine.mission_chat_turns.states import INFLIGHT_TURN_STATES
    from agent_runtime.install_roots import session_owner_chats
    from agent_runtime.store import owner_runs_chat

    # MUTATION: read the records here too and a question the old engine asked keeps the chat busy for good.
    if session_owner_chats():
        return owner_runs_chat(session_id)
    return bool(any(turn["state"] in INFLIGHT_TURN_STATES for turn in mission_chat_turn_records(session_id=session_id))
                or unsettled_chat_receipts({session_id, *scopes}, peer_prefix=peer_prefix)
                or waiting_clarify_ticket(session_id))
