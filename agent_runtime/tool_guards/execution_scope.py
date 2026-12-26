"""The chat a running turn's tools work for (the terminal shares one container for all of that chat's commands), and the
folders its terminal may stand in."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "models"
__all__ = ["current_tool_execution_scope", "terminal_folders", "tool_execution_scope"]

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

    terminal = sys.modules.get("tools.terminal_tool")  # not loaded: no terminal ran yet
    last = terminal.get_session_cwd(get_current_session_key()) if terminal else None
    return [folder for folder in (last, scope_terminal_cwd()) if folder] or [_here()]


def _here() -> str:
    try:
        return os.getcwd()
    except OSError:  # the folder was removed under this process
        return os.sep
