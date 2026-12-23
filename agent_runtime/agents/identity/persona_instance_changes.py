"""Who hears that an agent's working state may have moved: a listener list the stores call DOWN into.

The instance store (a write that moves ``state`` or the active-lane fields) and the chat-turn
presence (a turn's start and end) call :func:`instance_may_have_changed`; they import nothing
above them. ``agent_runtime/serve/socket/instance_push.py`` registers here and tells
the Eternias that watch the agent's workspace (row
RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).

One more fact rides the same kind of list, for the paired computers' announcement (``devices.roster_moved``):
:func:`instance_listing_changed` — the instance store created, renamed, re-placed or archived an agent. Eternia's
own push that a list moved is read off the event log instead (``agent_runtime.serve.socket.list_changes``), where
the store writes ``persona_instance.listing_changed``, so another process's write is heard too.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Callable

__layer__ = "stores"

__all__ = [
    "add_instance_change_listener",
    "add_listing_listener",
    "instance_listing_changed",
    "instance_may_have_changed",
]

logger = logging.getLogger(__name__)

_LISTENERS: list[Callable[[str], None]] = []
_LISTING_LISTENERS: list[Callable[[str, tuple[str, ...]], None]] = []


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


def add_listing_listener(listener: Callable[[str, tuple[str, ...]], None]) -> None:
    if listener not in _LISTING_LISTENERS:
        _LISTING_LISTENERS.append(listener)


def instance_listing_changed(persona_instance_id: str, workspace_ids: Iterable[str]) -> None:
    """An agent's list row was created, renamed, re-placed or archived: tell every listener which agent
    and which workspaces' lists it left or joined."""

    workspaces = tuple(workspace_ids)
    for listener in tuple(_LISTING_LISTENERS):
        try:
            listener(persona_instance_id, workspaces)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("persona instance listing listener failed for %s", persona_instance_id, exc_info=True)

