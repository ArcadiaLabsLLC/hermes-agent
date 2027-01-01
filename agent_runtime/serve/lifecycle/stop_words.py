"""What a person reads when Hermes stopped in the middle of an answer: the original speaks of its gateway, which nobody
who uses Eternia knows. It stands at the answer at once, and in the chat when that is opened again. A Hermes of a
terminal or a service keeps the original's words."""

from __future__ import annotations

import functools
from typing import Any

from agent_runtime.store import owner_in_this_process

__layer__ = "lanes"
__all__ = ["say_a_stop_plainly"]

_STOPPED = "This answer was cut off because Hermes was stopped. It does not go on by itself. To try again, send your message again."
_RESTARTED = _STOPPED.replace("stopped", "restarted")


def say_a_stop_plainly() -> None:
    """Put on with the rest of Eternia's part (``owner_whole``)."""
    from gateway import session_settlement_recovery as settling

    notice_of = settling.owner_stop_notice
    if hasattr(notice_of, "__wrapped__"):
        return
    plain = {settling.SHUTDOWN_INTERRUPT_NOTICE: _STOPPED, settling.RESTART_INTERRUPT_NOTICE: _RESTARTED}

    @functools.wraps(notice_of)
    def said(*about: Any, **named: Any) -> str | None:
        notice = notice_of(*about, **named)
        # MUTATION: say it in every Hermes and the original's tests miss its own words.
        return plain.get(notice, notice) if owner_in_this_process() is not None else notice

    settling.owner_stop_notice = said
