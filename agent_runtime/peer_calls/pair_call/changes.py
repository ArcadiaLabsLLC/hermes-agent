"""Who hears that a paired computer's call opened, redialed or dropped: one listener list, no row content.

Row ``RT-PKG-ETERNIA-HEARS-WHEN-A-PAIRED-COMPUTERS-CALL-OPENS-OR-DROPS`` (H1). ``runtime.gateway.call.calls``
answers each call's generation and each dialer's state; this only says WHEN to re-read it. The registry calls
:func:`calls_changed` when it holds or forgets a call, a dialer when its state or last failure moves; the
serve's list push (``serve/socket/list_changes.py``) registers here and publishes ``runtime.lists.changed
{kind: calls}``. A listener is called with no arguments and must not raise into a call.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

__layer__ = "stores"

__all__ = ["add_call_change_listener", "calls_changed"]

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_listeners: list[Callable[[], None]] = []


def add_call_change_listener(listener: Callable[[], None]) -> None:
    """Register *listener* once; it runs on every change of a call or dialer of this process."""

    with _LOCK:
        if listener not in _listeners:
            _listeners.append(listener)


def calls_changed() -> None:
    """Tell every listener that a call or dialer moved. Never raises."""

    with _LOCK:
        listeners = list(_listeners)
    for listener in listeners:
        try:
            listener()
        except Exception:  # health: allow BLE001 -- a listener must never break a call
            logger.warning("call change listener failed", exc_info=True)
