"""Who hears that the Lens store moved: a listener list the store calls DOWN into.

:meth:`lens.store.LensStore._changed` (a monitor's draft written, sealed, dropped or its state switched;
an Episode opened or changing state; a receipt written or settled) calls :func:`lens_changed` after its
transaction commits; it imports nothing above it. ``agent_runtime.lens_push`` registers here and pushes
``runtime.lens.changed`` to the connections that subscribed (row
RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME).
"""

from __future__ import annotations

import logging
from typing import Callable

__layer__ = "stores"

__all__ = ["add_lens_change_listener", "lens_changed"]

logger = logging.getLogger(__name__)

#: (kind: monitor | episode | receipt, store_revision, monitor_id or None) -> None
LensChangeListener = Callable[[str, int, "str | None"], None]

_LISTENERS: list[LensChangeListener] = []


def add_lens_change_listener(listener: LensChangeListener) -> None:
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def lens_changed(kind: str, store_revision: int, monitor_id: str | None) -> None:
    """Tell every listener; a listener's failure is logged and never the caller's (the write already landed)."""

    for listener in tuple(_LISTENERS):
        try:
            listener(kind, store_revision, monitor_id)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("lens change listener failed for %s", kind, exc_info=True)
