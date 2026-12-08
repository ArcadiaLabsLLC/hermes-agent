"""Who hears that an agent's working state may have moved: a listener list the stores call DOWN into.

The instance store (a write that moves ``state`` or the active-lane fields) and the chat-turn
presence (a turn's start and end) call :func:`instance_may_have_changed`; they import nothing
above them. ``agent_runtime.persona_instance_push`` registers here and decides whether anything a
connected Eternia watches actually moved (row
RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).
"""

from __future__ import annotations

import logging
from typing import Callable

__layer__ = "stores"

__all__ = ["add_instance_change_listener", "instance_may_have_changed"]

logger = logging.getLogger(__name__)

_LISTENERS: list[Callable[[str], None]] = []


def add_instance_change_listener(listener: Callable[[str], None]) -> None:
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def instance_may_have_changed(persona_instance_id: str) -> None:
    """Tell every listener; a listener's failure is logged and never the caller's (the write already landed)."""

    for listener in tuple(_LISTENERS):
        try:
            listener(persona_instance_id)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("persona instance change listener failed for %s", persona_instance_id, exc_info=True)
