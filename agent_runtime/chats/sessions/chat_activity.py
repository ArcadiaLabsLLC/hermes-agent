"""A chat's live activity, told to whoever listens in this process: a turn starting or ending, a question
asked or answered; and which chats have a turn running right now.

The session owner's events say when a turn starts and ends. The chat permission store
(``chat_tools.tool_permissions``) says ``permission_changed`` when an operator sets a chat's permission mode. The serve's ``chats`` list notice registers here (``serve.socket.list_changes``),
so the stores call DOWN into a listener list and never import the serve. Turns run in the serve, so that
is where these are heard; a question asked by a command-line turn is not.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable
from enum import StrEnum

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

__all__ = [
    "ChatActivity",
    "add_chat_activity_listener",
    "chat_turn_running",
    "running_chat_turns",
    "reserve_chat_read_revision",
    "tell_chat_activity",
]


class ChatActivity(StrEnum):
    TURN_STARTED = "turn_started"
    TURN_ENDED = "turn_ended"
    ASKED = "asked"
    ANSWERED = "answered"
    PERMISSION_CHANGED = "permission_changed"
    CONTEXT_CHANGED = "context_changed"
    MODEL_CHANGED = "model_changed"
    APPROVALS_CHANGED = "approvals_changed"


_read_lock = threading.Lock()
_read_revision = 0


def reserve_chat_read_revision() -> int:
    """Order projections within this serve epoch, before collecting any facts."""
    global _read_revision
    with _read_lock:
        _read_revision += 1
        return _read_revision


#: ``(session_id, change, persona_instance_id or None)`` callbacks, in registration order.
_LISTENERS: list[Callable[[str, ChatActivity, str | None], None]] = []


def add_chat_activity_listener(listener: Callable[[str, ChatActivity, str | None], None]) -> None:
    """Register *listener* once (a second registration of the same callable is ignored)."""

    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def tell_chat_activity(session_id: str, change: ChatActivity, persona_instance_id: str | None = None) -> None:
    """Tell every listener; a listener that fails is logged and never fails the turn or the answer."""

    for listener in tuple(_LISTENERS):
        try:
            listener(session_id, change, persona_instance_id)
        except Exception:  # health: allow BLE001 -- a notice must never fail the write that caused it
            logging.getLogger(__name__).warning("chat activity %s of %s not told", change, session_id,
                                                exc_info=True)


class _RunningTurns:
    """The chats with a turn in flight in this process: root session id -> live turns."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.roots: Counter[str] = Counter()

    def reset(self) -> None:
        with self.lock:
            self.roots.clear()


_RUNNING = _RunningTurns()
register_process_state(__name__, _RUNNING.reset, holds=("_RUNNING",))


def chat_turn_running(session_id: str) -> bool:
    """Whether a turn of *session_id* is in flight in this process."""

    with _RUNNING.lock:
        return bool(_RUNNING.roots.get(session_id))


def running_chat_turns() -> frozenset[str]:
    """Every chat with a turn in flight in this process."""

    with _RUNNING.lock:
        return frozenset(_RUNNING.roots)
