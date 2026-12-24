"""Which chats are live: a turn running, or a question waiting."""

from __future__ import annotations


from dataclasses import dataclass
from typing import Any


__layer__ = "lanes"
__all__ = [
    "LiveChats",
    "live_chats",
]


@dataclass(frozen=True)
class LiveChats:
    """What :func:`live_chats` read: the pinned roots, each waiting question's token by chat, and the chats the
    session owner runs a turn of (``None``: it does not answer, so nobody knows), and of those the ones that wait for
    a person: a question, or a yes to a command."""

    roots: frozenset[str]
    waiting: dict[str, str]
    owner_running: frozenset[str] | None = frozenset()
    owner_waiting: frozenset[str] = frozenset()

    def mark_running(self, row: dict[str, Any]) -> None:
        # MUTATION: leave the row ``cold`` and test_a_silent_owners_agents_and_chats_are_not_said_to_be_idle reads idle.
        if self.owner_running is None:
            row["runtime_state"] = "unknown"
        elif row.get("session_id") in self.owner_running:
            row["runtime_state"] = "busy"
            # MUTATION: leave it out and test_a_chat_that_waits_for_a_yes_says_so_in_the_list only reads busy.
            if row.get("session_id") in self.owner_waiting:
                row["waiting"] = True


def live_chats() -> LiveChats:
    """Chats the bounded chat read keeps however old: a turn in flight, or a question waiting.

    A turn in flight: one the chat's session owner runs (``owner_work``).
    A waiting question: a chat whose newest turn asked a question still open and not moved past
    (``clarify_waiting``); its token, the asking turn's id, is kept by chat; a chat on the session owner carries its
    question's prompt id. Each read fails open to "none" — a pin is a promotion,
    never a gate.
    """

    from agent_runtime.store import shown_work

    work = shown_work()
    if not work.answered:
        return LiveChats(frozenset(), {}, None)
    waiting: dict[str, str] = {}
    try:
        from agent_runtime.turn_requests import open_clarify_tickets

        waiting = {ticket["chat_session_id"]: ticket["clarify_token"] for ticket in open_clarify_tickets(work=work)}
    except Exception:
        pass
    running = frozenset(chat.session_id for chat in work.chats)
    return LiveChats(frozenset(waiting) | running, waiting, running,
                     frozenset(chat.session_id for chat in work.chats if chat.waiting))
