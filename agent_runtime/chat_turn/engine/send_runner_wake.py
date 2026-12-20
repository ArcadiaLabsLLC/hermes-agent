"""The queued-send runner's wake: a send was queued or a root was freed, so the runner takes a pass now.

Below the runner (``chat_root_send_runner``, which waits on it between ticks) and the send queue that
rings it, so queueing a send never imports the runner. A wake is an optimisation; the runner also ticks.
"""

from __future__ import annotations

import threading

__layer__ = "stores"

#: Set by :func:`wake_queued_send_runner`; the runner clears it before each pass and waits on it between ticks.
WAKE = threading.Event()


def wake_queued_send_runner() -> None:
    """Ask the runner for a pass now (a send was queued, or a root was freed)."""

    WAKE.set()
