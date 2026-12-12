"""The TUI gateway's session internals the chat turn's gateway extensions read: a session's store handle, the turn
interrupt, the history-to-messages projection, the event replay ring, and the notification park the dispatch lane
claims a parked completion from. Nothing here decides; each door is the
upstream name, read at call time so a stub on ``tui_gateway.server`` or ``tui_gateway.event_replay`` still reaches it.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-TUI-GATEWAY-PUBLISHES-ITS-SESSION-STORE-INTERRUPT-AND-HISTORY-READS`` (the store handle, the turn
  interrupt and the history-to-messages projection)
- ``RT-PKG-A-RECONNECTING-TUI-CLIENT-CATCHES-UP-THROUGH-UPSTREAMS-PUBLIC-REPLAY-READS`` (the replay ring)
- none for the notification park: ``claim`` and ``unhold`` are already public, so its doors stay as the one place a
  fork module reaches the TUI gateway's park (the dispatch lane's ``completions`` is a lanes-layer module).
"""

from __future__ import annotations

from typing import Any, Callable, NamedTuple

__layer__ = "models"
__all__ = [
    "TuiReplayRing",
    "tui_claim_parked_notifications",
    "tui_history_to_messages",
    "tui_interrupt_session_turn",
    "tui_replay_ring",
    "tui_session_db",
    "tui_unhold_parked_notifications",
]


def tui_session_db(session: dict):
    """The session's store handle as a context manager, ``None`` inside when unavailable (``server._session_db``)."""
    from tui_gateway.server import _session_db

    return _session_db(session)


def tui_interrupt_session_turn(sid: str, session: dict, *, expected_execution_id: str | None) -> Any:
    """Interrupt the session's running turn if it is still the expected one (``server._interrupt_session_turn``)."""
    from tui_gateway.server import _interrupt_session_turn

    return _interrupt_session_turn(sid, session, expected_execution_id=expected_execution_id)


def tui_history_to_messages(history: Any, *, profile_home: Any) -> Any:
    """Stored history rows as the TUI's message list (``server._history_to_messages``)."""
    from tui_gateway.server import _history_to_messages

    return _history_to_messages(history, profile_home=profile_home)


class TuiReplayRing(NamedTuple):
    """The event replay ring's live state (``tui_gateway.event_replay``): read the maps only under ``lock``."""

    lock: Any
    buffers: Any
    next_seq: Any
    evicted_through: Any
    epoch: str
    thaw_params: Any


def tui_replay_ring() -> TuiReplayRing:
    """The ring's lock, buffers, next sequence, eviction marks, process epoch and thaw (``event_replay._replay_*``)."""
    from tui_gateway.event_replay import (
        _REPLAY_EPOCH,
        _replay_buffers,
        _replay_evicted_through,
        _replay_lock,
        _replay_next_seq,
        _thaw_params,
    )

    return TuiReplayRing(_replay_lock, _replay_buffers, _replay_next_seq, _replay_evicted_through, _REPLAY_EPOCH,
                         _thaw_params)


def tui_claim_parked_notifications(owns: Callable[[dict], bool]) -> list:
    """Parked notifications ``owns`` accepts, taken off the park (``notification_park.claim``); the caller passes
    them to :func:`tui_unhold_parked_notifications` once it has routed them."""
    from tui_gateway import notification_park

    return notification_park.claim(owns)


def tui_unhold_parked_notifications(events: list) -> None:
    """End the held-copy marks the park took for claimed ``events`` (``notification_park.unhold``)."""
    from tui_gateway import notification_park

    notification_park.unhold(events)
