"""Tells Eternia that a paired computer's call opened, redialed or dropped: one ``runtime.lists.changed {kind: calls}``, no row content.

Row ``RT-PKG-ETERNIA-HEARS-WHEN-A-PAIRED-COMPUTERS-CALL-OPENS-OR-DROPS`` (H1). ``runtime.gateway.call.calls``
answers each call's generation and each dialer's state; this only says WHEN to re-read it. The registry calls
:func:`calls_changed` when it holds or forgets a call, a dialer when its state or last failure moves, and it
publishes through the serve's list push (``agent_runtime.serve.publish_list_change``): the calls sit on the serve,
so the serve never reaches back here for them (row
``RT-PKG-THE-SERVE-REACHES-THE-CALLS-BETWEEN-YOUR-DEVICES-ONLY-THROUGH-WHAT-ITS-ENTRY-HANDS-IT``).
"""

from __future__ import annotations

import logging

__layer__ = "lanes"

__all__ = ["calls_changed"]

logger = logging.getLogger(__name__)


def calls_changed() -> None:
    """Tell every subscribed connection that a call, a dialer or a phone's offer moved. Never raises into a call."""

    from agent_runtime.serve import ListKind, publish_list_change

    try:
        publish_list_change(ListKind.CALLS, {})
    except Exception:  # health: allow BLE001 -- a list push must never break a call
        logger.warning("call change push failed", exc_info=True)
