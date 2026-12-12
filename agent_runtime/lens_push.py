"""The push that tells a connected Eternia the Lens moved: ``runtime.lens.changed``.

Row RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME. A connection subscribes with
``runtime.lens.subscribe``; every low-churn Lens transition (``lens.store.LensStore._changed``: a monitor's
draft, seal, drop or state; an Episode opening or changing state; a receipt written or settled) then sends
it ``{store_revision, kind, monitor_id}`` once — no Lens data: ``runtime.lens.fold`` stays the one read.
Row RT-PKG-THE-LENS-PUSH-ALSO-FIRES-WHEN-A-FEED-READING-LANDS-OR-A-SHARED-RECIPE-CHANGES adds kind ``reading``
(once per monitor a poll pass wrote readings for, and once per accepted push body) and kind ``recipe`` (a
recipe shared, withdrawn or added, or a pull that moved the shelf; no monitor named). An active Episode's
ticks still send nothing. The kinds are listed once, in ``lens.changes``.
"""

from __future__ import annotations

from agent_runtime.lens.changes import add_lens_change_listener
from agent_runtime.serve_workspace_subscriptions import LENS_SUBSCRIPTIONS, publish_lens_notice

__layer__ = "lanes"

__all__ = ["publish_lens_change"]


def publish_lens_change(kind: str, store_revision: int, monitor_id: str | None, owner: str | None) -> int:
    """Push one Lens change to every subscribed connection whose account may read the monitor (``owner``,
    its sealing account; a change naming no monitor reaches all); with none, nothing is built."""

    if not LENS_SUBSCRIPTIONS.has_subscribers():
        return 0
    # MUTATION: return 0 here and test_a_lens_write_pushes_one_notice_to_a_subscriber reddens.
    return publish_lens_notice({"store_revision": store_revision, "kind": kind, "monitor_id": monitor_id}, owner)


# The store calls down into nothing: it keeps the listener list and this lane registers into it when it
# loads, which is in the process that holds the subscribers (``runtime.lens.subscribe``).
add_lens_change_listener(publish_lens_change)
