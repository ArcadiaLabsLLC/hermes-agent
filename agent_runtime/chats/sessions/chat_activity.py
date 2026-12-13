"""A chat's live activity, told to whoever listens in this process: a turn starting or ending, a question
asked or answered.

The continuity registry (``persona_chat_continuity.runtime_registry``) says ``turn_started`` when a chat's
runtime moves into ``busy`` and ``turn_ended`` when it leaves it; the clarify-ticket store
(``persona_chat_continuity.clarify_tickets``) says ``asked`` when a question's ticket opens and ``answered``
when it is answered or dismissed. The serve's ``chats`` list notice registers here (``serve.socket.list_changes``),
so the stores call DOWN into a listener list and never import the serve. Turns run in the serve, so that
is where these are heard; a question asked by a command-line turn is not.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from enum import StrEnum

__layer__ = "models"

__all__ = ["ChatActivity", "add_chat_activity_listener", "tell_chat_activity"]


class ChatActivity(StrEnum):
    TURN_STARTED = "turn_started"
    TURN_ENDED = "turn_ended"
    ASKED = "asked"
    ANSWERED = "answered"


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
