"""Who hears that an agent's working state may have moved: a listener list the stores call DOWN into.

The instance store (a write that moves ``state`` or the active-lane fields) and the chat-turn
presence (a turn's start and end) call :func:`instance_may_have_changed`; they import nothing
above them. ``agent_runtime/serve/instance_push.py`` registers here and decides whether anything a
connected Eternia watches actually moved (row
RT-FU-HERMES-SAYS-WHETHER-EACH-AGENT-IS-WORKING-AND-READY-AND-PUSHES-THE-CHANGE).

Two more facts ride the same kind of list, for the push that says a list moved
(``agent_runtime.serve.list_changes``): :func:`instance_listing_changed` — the instance store
created, renamed, re-placed or archived an agent (row
RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-IS-ADDED-RENAMED-PLACED-OR-REMOVED-WITHOUT-THE-FRAME) — and
:func:`chat_listed` — a new chat of an agent's now exists (row
RT-PKG-ETERNIA-HEARS-WHEN-A-NEW-CHAT-IS-LISTED-WITHOUT-THE-FRAME).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Callable

__layer__ = "stores"

__all__ = [
    "add_chat_listed_listener",
    "add_instance_change_listener",
    "add_listing_listener",
    "chat_listed",
    "instance_listing_changed",
    "instance_may_have_changed",
]

logger = logging.getLogger(__name__)

_LISTENERS: list[Callable[[str], None]] = []
_LISTING_LISTENERS: list[Callable[[str, tuple[str, ...]], None]] = []
_CHAT_LISTENERS: list[Callable[[str, str, "str | None"], None]] = []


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


def add_chat_listed_listener(listener: Callable[[str, str, "str | None"], None]) -> None:
    if listener not in _CHAT_LISTENERS:
        _CHAT_LISTENERS.append(listener)


def instance_listing_changed(persona_instance_id: str, workspace_ids: Iterable[str | None]) -> None:
    """An agent's list row was created, renamed, re-placed or archived: tell every listener which agent
    and which workspaces' lists it left or joined (each once, ``None`` dropped)."""

    workspaces = tuple(dict.fromkeys(item for item in workspace_ids if item))
    for listener in tuple(_LISTING_LISTENERS):
        try:
            listener(persona_instance_id, workspaces)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("persona instance listing listener failed for %s", persona_instance_id, exc_info=True)


def chat_listed(persona_instance_id: str, session_id: str, client_scope: str | None) -> None:
    """A new chat of the agent's exists: tell every listener the agent, the chat and its recorded owner
    (``None``: untagged)."""

    for listener in tuple(_CHAT_LISTENERS):
        try:
            listener(persona_instance_id, session_id, client_scope)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("chat listed listener failed for %s", session_id, exc_info=True)
