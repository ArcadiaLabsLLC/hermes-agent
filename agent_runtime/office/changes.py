"""Who hears that a workspace's office moved: a listener list the office store calls DOWN into.

:func:`notify_office_change` is called once per office write that changed the floor, after the write and under its
lock, by the store's write lanes: an actor placed, moved or archived (``actor_writes``, ``archive``, ``adoption``),
a surface's folders written (``surface_writes``, ``adoption``), a sync hold parked or cleared (``conflicts``), a surface
archived (``archive``).

It imports nothing above it. The serve registers ``serve_workspace_subscriptions.publish_office_change`` here (on
``runtime.office.subscribe``), which pushes ``runtime.office.patch`` ``{workspace_id}`` to the connections watching
that workspace, so Eternia re-reads ``runtime.office.get`` (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL).
"""

from __future__ import annotations

import logging
from typing import Callable

__layer__ = "stores"

__all__ = ["add_office_change_listener", "notify_office_change", "remove_office_change_listener"]

logger = logging.getLogger(__name__)

#: (workspace_id) -> None.
OfficeChangeListener = Callable[[str], None]

_LISTENERS: list[OfficeChangeListener] = []


def add_office_change_listener(listener: OfficeChangeListener) -> None:
    """Hear every office change; adding the same listener twice keeps one."""

    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def remove_office_change_listener(listener: OfficeChangeListener) -> None:
    if listener in _LISTENERS:
        _LISTENERS.remove(listener)


def notify_office_change(workspace_id: str) -> None:
    """Tell every listener; a listener's failure is logged and never the caller's (the write already landed)."""

    for listener in tuple(_LISTENERS):
        try:
            listener(workspace_id)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("office change listener failed for %s", workspace_id, exc_info=True)
