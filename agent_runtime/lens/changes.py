"""Who hears that the Lens store moved: a listener list the store calls DOWN into.

:func:`lens_changed` is called after the change has landed, by:

* ``monitor`` / ``episode`` / ``receipt`` — :meth:`lens.store.LensStore._changed` (a monitor's draft written,
  sealed, dropped or its state switched; an Episode opened or changing state; a receipt written or settled);
* ``reading`` — :meth:`lens.store.LensStore.announce_reading`: the poller once per monitor a poll pass wrote a
  reading for (a gap is a reading too), and the push door once per body it accepts;
* ``action`` — an owner answered a proposal or an undo attempt finished;
* ``ingress`` — a monitor route was registered or revoked, or the home listener bind changed (no monitor);
* ``recipe`` — :func:`lens.recipe_shelf.announce` (a recipe shared, withdrawn or added) and a realm pull that
  changed the shelf (:func:`lens.recipe_shelf.apply_lens_recipe_pull`), naming no monitor.

It imports nothing above it. The serve registers ``serve_workspace_subscriptions.publish_lens_change`` here (on
``runtime.lens.subscribe``), which pushes ``runtime.lens.changed`` to the connections that subscribed (rows RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME,
RT-PKG-THE-LENS-PUSH-ALSO-FIRES-WHEN-A-FEED-READING-LANDS-OR-A-SHARED-RECIPE-CHANGES).
"""

from __future__ import annotations

import logging
from typing import Callable

__layer__ = "stores"

__all__ = ["UNREADABLE_OWNER", "add_lens_change_listener", "lens_changed"]

logger = logging.getLogger(__name__)

#: (kind: monitor | episode | receipt | reading | recipe | action | ingress, store_revision, monitor_id or None, the monitor's recorded owner) -> None.
#: The owner is the account that sealed the monitor (``None``: none, or no monitor named; :data:`UNREADABLE_OWNER`
#: when it could not be read, which no account rule admits), so the push reaches only its readers.
LensChangeListener = Callable[[str, int, "str | None", "str | None"], None]

_LISTENERS: list[LensChangeListener] = []

#: A monitor owner that could not be read: not an account scope, so the push's owner rule admits only the
#: unscoped operator (``serve_workspace_subscriptions.watch_as_account`` fails closed on it).
UNREADABLE_OWNER = "unreadable"


def add_lens_change_listener(listener: LensChangeListener) -> None:
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def lens_changed(kind: str, store_revision: int, monitor_id: str | None, owner: str | None) -> None:
    """Tell every listener; a listener's failure is logged and never the caller's (the write already landed)."""

    for listener in tuple(_LISTENERS):
        try:
            listener(kind, store_revision, monitor_id, owner)
        except Exception:  # health: allow BLE001 -- a listener is a notification, never the write it reports
            logger.warning("lens change listener failed for %s", kind, exc_info=True)
