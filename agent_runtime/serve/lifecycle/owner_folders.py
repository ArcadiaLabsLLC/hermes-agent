"""The original's questions about our own fixed places, which a turn asks again at each of its steps, answered once a
turn. None of them decides what an agent may open: those rules look for themselves each time."""

from __future__ import annotations

import functools
import os
from typing import Any

from agent_runtime.agent_views import ask_once_per_question
from agent_runtime.observability import FOLDERS, work_summed
from agent_runtime.upstream_doors import once_a_turn
from agent_runtime.vocabulary import or_leave, when_whole

__layer__ = "lanes"
__all__ = ["look_for_folders_once"]


def look_for_folders_once() -> None:
    """Called at each profile's registration; takes hold once a process."""
    ask_once_per_question()
    when_whole("hermes_constants", "whose-home-once-a-turn", or_leave(_whose_home_once_a_turn))


def _whose_home_once_a_turn(constants: Any) -> None:
    """Which profile a home is: seven times for one command, to find the shell and the folder it goes on in."""
    ask = constants.profile_name_for_home
    if hasattr(ask, "__wrapped__"):
        return

    @functools.wraps(ask)
    def asked(path: Any) -> str | None:
        # The name follows from the path, the root and where links lead.
        # MUTATION: leave the path out and test_a_turn_looks_once_whose_home_it_is gives both homes one name.
        with work_summed(FOLDERS):
            root = str(constants.get_default_hermes_root())
            return once_a_turn(("whose home", os.fspath(path) if path else None, root), lambda: ask(path))

    constants.profile_name_for_home = asked
