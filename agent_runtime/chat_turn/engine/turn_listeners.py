"""Who hears a chat turn's accept and its end, from features above the turn pipeline.

Two moments of a turn matter to features the pipeline sits below: a send was accepted into a chat (Home's ready
chat is taken off Home, ``home_next_chat.promote_on_send``) and a turn ended (a chat shared into workspaces
exports the turn, ``workspace_chat_turn_end.export_after_turn``). The pipeline announces each here; the process
start subscribes the features (``install_harness_globals``), so the pipeline imports neither.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

__all__ = [
    "add_send_accepted_listener", "add_turn_ended_listener", "announce_send_accepted", "announce_turn_ended",
]


class _TurnListeners:
    """The subscribed listeners, once each, in subscription order."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        #: ``listener(session_id)``: a send was accepted into chat ``session_id`` (None when it names none yet).
        self.send_accepted: list[Callable[[str | None], Any]] = []
        #: ``listener(session_db, session_id, *, persona_instance_id, workspace_id)``: a turn of the chat ended.
        self.turn_ended: list[Callable[..., Any]] = []


_LISTENERS = _TurnListeners()
register_process_state(__name__, _LISTENERS.reset, holds=("_LISTENERS",))


def add_send_accepted_listener(listener: Callable[[str | None], Any]) -> None:
    """Call ``listener(session_id)`` on every accepted send (once per listener)."""

    if listener not in _LISTENERS.send_accepted:
        _LISTENERS.send_accepted.append(listener)


def add_turn_ended_listener(listener: Callable[..., Any]) -> None:
    """Call ``listener(session_db, session_id, persona_instance_id=..., workspace_id=...)`` at every turn's end."""

    if listener not in _LISTENERS.turn_ended:
        _LISTENERS.turn_ended.append(listener)


def announce_send_accepted(session_id: str | None) -> None:
    """Tell every send-accepted listener; a listener's failure propagates, as the call it replaces did."""

    for listener in tuple(_LISTENERS.send_accepted):
        listener(session_id)


def announce_turn_ended(session_db: Any, session_id: str | None, *, persona_instance_id: str | None,
                        workspace_id: str | None) -> None:
    """Tell every turn-ended listener; a listener's failure propagates to the pipeline, which logs it."""

    for listener in tuple(_LISTENERS.turn_ended):
        listener(session_db, session_id, persona_instance_id=persona_instance_id, workspace_id=workspace_id)
