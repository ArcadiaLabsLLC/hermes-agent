"""The native gateway's session table, as an in-process peer reads and releases its attachments.

An in-process peer (``conversations.in_process_peer``) needs two things of ``tui_gateway.server``
that the gateway keeps behind private names: whether any session it opened is still in the table,
and the gateway's own disconnect decision for its transport. Upstream has no public door for
either, so this fork seam owns the reach: the caller hands in the gateway module (as the gateway
hands itself to every fork ``register``), and no fork module imports those private names
(row ``RT-PKG-EVERY-LANE-CAN-REWRITE-THE-LAYER-BASELINE-AGAIN``).
"""

from __future__ import annotations

from collections.abc import Iterable
from types import ModuleType

__layer__ = "stores"

__all__ = ["any_session_open", "release_transport"]


def any_session_open(gateway: ModuleType, session_ids: Iterable[str]) -> bool:
    """True while any of ``session_ids`` is still in the gateway's session table."""

    with gateway._sessions_lock:
        sessions = gateway._sessions
        return any(sid in sessions for sid in session_ids)


def release_transport(gateway: ModuleType, transport, *, session_id: str | None, end_reason: str) -> None:
    """Release ``transport``'s attachments through the gateway's own disconnect decision."""

    gateway._close_sessions_for_transport(transport, session_id=session_id, end_reason=end_reason)
