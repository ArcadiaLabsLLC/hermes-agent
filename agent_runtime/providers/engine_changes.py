"""Says, once for each change, that ``runtime.engines.in_use`` answers something else of this process.

An engine is checked at its first use, which may be long after Eternia asked. The chats' process is another one than the
serve that Eternia listens to, so each process writes the change on the event log and the serve's follower sends it on
(``list_changes``, kind ``engines``).
"""

from __future__ import annotations

import logging

from hermes_time import now

from agent_runtime.install_roots import engine_door

__layer__ = "stores"
__all__ = ["ENGINES_CHANGED", "tell_engine_changes"]

logger = logging.getLogger(__name__)

ENGINES_CHANGED = "engines.changed"


def tell_engine_changes() -> None:
    """Have this process log it each time an engine it was handed is left out, for another reason, or used after all."""

    if _log_change not in engine_door.listeners:
        engine_door.listeners.append(_log_change)
        if engine_door.problems():  # found as it started, which nobody could hear
            _log_change()


def _log_change() -> None:
    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    try:
        EventLog().append(Event(type=ENGINES_CHANGED, task_id=None, run_id=None, persona_id=None, ts=now(), payload={}))
    except Exception:  # health: allow BLE001 -- it is told from inside an import, which must go on
        logger.warning("a changed engine was not told", exc_info=True)
