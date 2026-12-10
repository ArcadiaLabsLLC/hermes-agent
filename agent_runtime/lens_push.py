"""The push that tells a connected Eternia the Lens moved: ``runtime.lens.changed``.

Row RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME. A connection subscribes with
``runtime.lens.subscribe``; every low-churn Lens transition (``lens.store.LensStore._changed``: a monitor's
draft, seal, drop or state; an Episode opening or changing state; a receipt written or settled) then sends
it ``{store_revision, kind, monitor_id}`` once — no Lens data: ``runtime.lens.fold`` stays the one read.
Observations and an active Episode's ticks send nothing, as they append no event.
"""

from __future__ import annotations

from agent_runtime.lens.changes import add_lens_change_listener
from agent_runtime.serve_workspace_subscriptions import LENS_SUBSCRIPTIONS, LENS_WATCH_KEY

__layer__ = "lanes"

__all__ = ["publish_lens_change"]


def publish_lens_change(kind: str, store_revision: int, monitor_id: str | None) -> int:
    """Push one Lens change to every subscribed connection; with none, nothing is built."""

    if not LENS_SUBSCRIPTIONS.has_subscribers():
        return 0
    # MUTATION: return 0 here and test_a_lens_write_pushes_one_notice_to_a_subscriber reddens.
    return LENS_SUBSCRIPTIONS.publish(LENS_WATCH_KEY, {"store_revision": store_revision, "kind": kind,
                                                       "monitor_id": monitor_id})


# The store calls down into nothing: it keeps the listener list and this lane registers into it when it
# loads, which is in the process that holds the subscribers (``runtime.lens.subscribe``).
add_lens_change_listener(publish_lens_change)
