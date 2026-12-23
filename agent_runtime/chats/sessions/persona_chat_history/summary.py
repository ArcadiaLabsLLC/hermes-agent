"""Which chats are live: a turn running, or a question waiting."""

from __future__ import annotations


from dataclasses import dataclass
from typing import Any


__layer__ = "lanes"
__all__ = [
    "LiveChats",
    "live_chat_roots",
    "live_chats",
]


@dataclass(frozen=True)
class LiveChats:
    """What :func:`live_chats` read: the pinned roots, each waiting question's token by chat, and the chats the
    session owner runs a turn of."""

    roots: frozenset[str]
    waiting: dict[str, str]
    owner_running: frozenset[str] = frozenset()

    def mark_running(self, row: dict[str, Any]) -> None:
        if row.get("session_id") in self.owner_running:
            row["runtime_state"] = "busy"


def live_chat_roots() -> frozenset[str]:
    """The chats the bounded chat read keeps however old (:func:`live_chats`)."""

    return live_chats().roots


def live_chats() -> LiveChats:
    """Chats the bounded chat read keeps however old: a turn in flight, or a question waiting.

    A turn in flight: any journal record read as in flight (``inflight_turn_rows``).
    A waiting question: a chat whose newest turn asked a question still open and not moved past
    (``clarify_waiting``); its token, the asking turn's id, is kept by chat; a chat on the session owner carries its
    question's prompt id. Each read fails open to "none" — a pin is a promotion,
    never a gate.
    """

    roots: set[str] = set()
    waiting: dict[str, str] = {}
    try:
        from agent_runtime.chat_turn import inflight_turn_rows

        roots.update(row["session_id"] for row in inflight_turn_rows() if row.get("session_id"))
    except Exception:
        pass
    try:
        from agent_runtime.chat_turn import open_clarify_tickets

        for ticket in open_clarify_tickets():
            roots.add(ticket["chat_session_id"])
            waiting[ticket["chat_session_id"]] = ticket["clarify_token"]
    except Exception:
        pass
    from agent_runtime.store import owner_work

    running = frozenset(chat.session_id for chat in owner_work().chats)
    return LiveChats(frozenset(roots) | running, waiting, running)
