"""Whether a chat may have a turn in it: what a change to the chat (its history, model, approvals) asks first."""

from __future__ import annotations

__layer__ = "stores"
__all__ = ["chat_may_be_busy"]


def chat_may_be_busy(session_id: str) -> bool:
    """The chat's session owner says; one that does not answer reads busy."""

    from agent_runtime.store import owner_runs_chat

    return owner_runs_chat(session_id)
