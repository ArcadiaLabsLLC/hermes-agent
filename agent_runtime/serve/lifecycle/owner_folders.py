"""The original's questions about our own fixed places, which a turn asks again at each of its steps, answered once a turn
or once a question. None of them decides what an agent may open: those rules look for themselves each time."""

from __future__ import annotations

import functools
import os
from typing import Any

from agent_runtime.agent_views import ask_once_per_question
from agent_runtime.observability import FOLDERS, work_summed
from agent_runtime.upstream_doors import once_a_turn
from agent_runtime.vocabulary import one_reading, when_whole

__layer__ = "lanes"
__all__ = ["look_for_folders_once"]


def look_for_folders_once() -> None:
    """Called at each profile's registration; takes hold once a process."""
    ask_once_per_question()
    when_whole("hermes_constants", "whose-home-once-a-turn", _whose_home_once_a_turn)
    when_whole("tools.toolsets", "one-look-for-a-sign-in", _look_for_a_sign_in_as_one_question)


def _whose_home_once_a_turn(constants: Any) -> None:
    """Which profile a home is: seven times for one command, to find the shell and the folder it goes on in."""
    ask = constants.profile_name_for_home
    if hasattr(ask, "__wrapped__"):
        return

    @functools.wraps(ask)
    def asked(path: Any) -> str | None:
        # The name follows from the path, the root and where links lead; the root follows from HERMES_HOME.
        # MUTATION: leave the path out and test_a_turn_looks_once_whose_home_it_is gives both homes one name.
        with work_summed(FOLDERS):
            return once_a_turn(("whose home", os.fspath(path) if path else None, os.environ.get("HERMES_HOME")), lambda: ask(path))

    constants.profile_name_for_home = asked


def _look_for_a_sign_in_as_one_question(toolsets: Any) -> None:
    """Whether xAI is signed in reads three files, and works out for each where the sign-ins lie."""
    ask = toolsets._xai_credentials_present
    if hasattr(ask, "__wrapped__"):
        return

    @functools.wraps(ask)
    def asked() -> bool:
        # The files are read each time; only where they lie is shared, until this one answer is there.
        # MUTATION: ask without it and test_a_sign_in_is_looked_for_as_one_question counts more than one.
        with one_reading():
            return ask()

    toolsets._xai_credentials_present = asked
