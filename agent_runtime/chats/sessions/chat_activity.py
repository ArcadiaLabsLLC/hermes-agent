"""A chat's live activity, told to whoever listens in this process: a turn starting or ending, a question
asked or answered; and which chats have a turn running right now.

A chat turn's presence (``chat_turn.engine.chat_turn_presence``) says :func:`chat_turn_started` once the turn's
write-ahead puts it in flight and :func:`chat_turn_ended` when the turn leaves, by whatever exit; this module keeps
the running chats from those two calls (the one record of it, read by the chat lists as ``busy`` whether or
not resident chats are on) and tells ``turn_started``/``turn_ended`` when a chat starts or stops running. The
clarify path
(``chat_request._mission_chat_clarify_request_payload``) says ``asked`` when a turn asks a question and
``runtime.chat.clarify.dismiss`` says ``answered`` when it is dismissed; the chat permission store (``chat_tools.tool_permissions``) says
``permission_changed`` when an operator sets a chat's permission mode. The serve's ``chats`` list notice registers here (``serve.socket.list_changes``),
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
    "chat_turn_ended",
    "chat_turn_running",
    "chat_turn_started",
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


def chat_turn_started(session_id: str, persona_instance_id: str | None = None) -> None:
    """A turn of *session_id* is in flight; tells ``turn_started`` when the chat starts running."""

    if not session_id:
        return
    with _RUNNING.lock:
        _RUNNING.roots[session_id] += 1
        began = _RUNNING.roots[session_id] == 1
    if began:
        tell_chat_activity(session_id, ChatActivity.TURN_STARTED, persona_instance_id)


def chat_turn_ended(session_id: str, persona_instance_id: str | None = None) -> None:
    """A turn of *session_id* left; tells ``turn_ended`` when the chat has no turn left running."""

    if not session_id:
        return
    with _RUNNING.lock:
        if not _RUNNING.roots[session_id]:
            _RUNNING.roots.pop(session_id, None)
            return
        _RUNNING.roots[session_id] -= 1
        ended = not _RUNNING.roots[session_id]
        if ended:
            del _RUNNING.roots[session_id]
    # MUTATION: drop this tell and test_a_running_turn_reads_busy_on_both_chat_lists hears no turn_ended.
    if ended:
        tell_chat_activity(session_id, ChatActivity.TURN_ENDED, persona_instance_id)


def chat_turn_running(session_id: str) -> bool:
    """Whether a turn of *session_id* is in flight in this process."""

    with _RUNNING.lock:
        return bool(_RUNNING.roots.get(session_id))


def running_chat_turns() -> frozenset[str]:
    """Every chat with a turn in flight in this process."""

    with _RUNNING.lock:
        return frozenset(_RUNNING.roots)
