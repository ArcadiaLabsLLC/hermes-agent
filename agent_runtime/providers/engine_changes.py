"""Says, once for each change, that ``runtime.engines.in_use`` answers something else.

An engine is checked at its first use, which may be long after Eternia asked; and the chats' process may leave and another
start on other copies. That process is another one than the serve that Eternia listens to, so each writes the change on the
event log and the serve's follower sends it on (``list_changes``, kind ``engines``). A serve's own start is told only when
it leaves an engine out: who subscribes there asks anyway.
"""

from __future__ import annotations

import logging

from hermes_time import now

from agent_runtime.install_roots import engine_door

__layer__ = "stores"
__all__ = ["ENGINES_CHANGED", "tell_engine_changes", "tell_engines_at_the_start"]

logger = logging.getLogger(__name__)

ENGINES_CHANGED = "engines.changed"


def tell_engine_changes(*, start_is_told: bool = False) -> None:
    """Have this process log it each time an engine it was handed is left out, for another reason, or used after all. One
    that is left out already is told at once, unless ``start_is_told``: :func:`tell_engines_at_the_start` follows."""

    if _log_change not in engine_door.listeners:
        engine_door.listeners.append(_log_change)
        if engine_door.problems() and not start_is_told:  # found as it started, which nobody could hear
            _log_change()


def tell_engines_at_the_start() -> None:
    """For the chats' process, once it can be asked: it took another one's place, so what is in use has changed even when
    each engine is fit. One that was handed none has nothing to tell."""

    # MUTATION: ask for problems alone and test_a_new_chat_process_tells_once_that_it_can_be_asked hears nothing.
    if engine_door.folders() or engine_door.problems():
        _log_change()


def _log_change() -> None:
    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    try:
        EventLog().append(Event(type=ENGINES_CHANGED, task_id=None, run_id=None, persona_id=None, ts=now(), payload={}))
    except Exception:  # health: allow BLE001 -- it is told from inside an import, which must go on
        logger.warning("a changed engine was not told", exc_info=True)
