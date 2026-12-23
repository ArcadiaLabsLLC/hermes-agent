"""Close one serve's lines with a removed device: its connections, its chat link, its lanes and the calls either way.

``devices.removal`` takes the rows and then asks every serve in this process (:func:`agent_runtime.devices.add_line_closer`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.devices import GoneLines, drop_session_remote_callers

__layer__ = "lanes"

__all__ = ["REASON_REMOVED", "close_removed_lines"]

#: Why the connection closed, in the serve's log.
REASON_REMOVED = "device_removed"


def close_removed_lines(session: Any, gone: GoneLines) -> int:
    """Close what *session* holds open for these ids; the count. Another root's removal is not this serve's."""

    root = getattr(session, "store_root_path", None)
    if root is None or Path(root).resolve() != gone.store_root:
        return 0

    def theirs(connection: Any) -> bool:
        return connection.device_id in gone.device_ids or connection.peer_install_id in gone.install_ids

    # A chat link and every subscription end with their connection (``_on_connection_closed``).
    closed = drop_session_remote_callers(session, REASON_REMOVED, remote=theirs)
    lanes = getattr(session, "reverse_lanes", None)
    # MUTATION: skip the lanes and test_a_removed_devices_lane_into_it_is_closed keeps the phone's lane open.
    if lanes is not None:
        closed += lanes.drop_far(gone.device_ids, gone.install_ids, reason=REASON_REMOVED)
    return closed
