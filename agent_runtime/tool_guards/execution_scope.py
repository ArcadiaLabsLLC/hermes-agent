"""The chat a running turn's tools work for (the terminal shares one container for all of that chat's commands), and the
folders its terminal may stand in."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from agent_runtime.tool_guards.path_identity import only_as_written
from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "models"
__all__ = ["current_tool_execution_scope", "terminal_folders", "tool_execution_scope", "where_it_leads"]

_TOOL_EXECUTION_SCOPE: ContextVar[str | None] = ContextVar(
    "persona_chat_tool_execution_scope", default=None
)


@contextmanager
def tool_execution_scope(scope_id: str | None) -> Iterator[None]:
    token = _TOOL_EXECUTION_SCOPE.set(safe_assignment_text(scope_id, limit=240))
    try:
        yield
    finally:
        _TOOL_EXECUTION_SCOPE.reset(token)


def current_tool_execution_scope() -> str | None:
    return _TOOL_EXECUTION_SCOPE.get()


def terminal_folders() -> list[str]:
    """Where the agent's terminal may stand: where its last ``cd`` left it and where it starts, else where this process does."""
    from agent.runtime_cwd import scope_terminal_cwd
    from approval.context import get_current_session_key

    # Not loaded, or another agent's first command is loading it: no terminal ran yet.
    # MUTATION: read it off the module at once and test_a_terminal_still_loading_left_no_folder reddens.
    left_in = getattr(sys.modules.get("tools.terminal_tool"), "get_session_cwd", None)
    last = left_in(get_current_session_key()) if left_in else None
    return [folder for folder in (last, scope_terminal_cwd()) if folder] or [_here()]


def where_it_leads(path: str) -> str:
    """*path* with its links followed. A hosted agent's names a file of its sandbox and is taken as written: nothing of this
    computer is looked up by it. So is one that is ``only_as_written``."""
    from terminal_backends.hosted_scope import hosted_scope

    # MUTATION: take every path as written and test_the_settings_that_every_agents_keys_are_read_from_ask's link is written to.
    return os.path.normpath(path) if only_as_written(path) or hosted_scope() is not None else os.path.realpath(path)


def _here() -> str:
    try:
        return os.getcwd()
    except OSError:  # the folder was removed under this process
        return os.sep
