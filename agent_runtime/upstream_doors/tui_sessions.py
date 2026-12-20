"""The TUI gateway's notification park the dispatch lane claims a parked completion from. Nothing here decides;
``claim`` and ``unhold`` are already public, so these doors stay as the one place a fork module reaches the TUI
gateway's park (the dispatch lane's ``completions`` is a lanes-layer module).
"""

from __future__ import annotations

from typing import Callable

__layer__ = "models"
__all__ = [
    "tui_claim_parked_notifications",
    "tui_unhold_parked_notifications",
]


def tui_claim_parked_notifications(owns: Callable[[dict], bool]) -> list:
    """Parked notifications ``owns`` accepts, taken off the park (``notification_park.claim``); the caller passes
    them to :func:`tui_unhold_parked_notifications` once it has routed them."""
    from tui_gateway import notification_park

    return notification_park.claim(owns)


def tui_unhold_parked_notifications(events: list) -> None:
    """End the held-copy marks the park took for claimed ``events`` (``notification_park.unhold``)."""
    from tui_gateway import notification_park

    notification_park.unhold(events)
