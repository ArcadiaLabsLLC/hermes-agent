"""Whether a live serve connection is one of your devices or installs: the serve identifies, the devices feature drops.

``devices.drop_remote_callers`` and ``drop_session_remote_callers`` take this predicate from the serve's wiring
instead of turning a connection into a caller themselves.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.serve_methods.authorization.callers import caller_for_connection
from agent_runtime.devices import is_remote_user

__layer__ = "lanes"

__all__ = ["remote_connection"]


def remote_connection(connection: Any) -> bool:
    """True for a connection whose transport-proved caller is a paired device (either kind) or a paired install."""

    return is_remote_user(caller_for_connection(connection))
