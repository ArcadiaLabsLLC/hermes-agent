"""What an agent's code and its tool servers are started with is that agent's own, in a program that runs several agents.

Upstream gives both the program's own temp folder, which is another agent's or nobody's, and gives code the terminal
settings of the agent whose home the program was started in. A command in the terminal gets its agent's own already.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import function_in, when_whole

__layer__ = "models"
__all__ = ["start_programs_in_their_agents_place"]


def start_programs_in_their_agents_place() -> None:
    _after("tools.code_execution_env", "_build_child_env", _terminal_settings, _temp_folder)
    _after("tools.mcp.transport", "_build_safe_env", _temp_folder)


def _after(module: str, name: str, *changes: Callable[[dict[str, str]], None]) -> None:
    def put(loaded: Any) -> None:
        owner, last, build, _wrapper = function_in(loaded, name)
        if hasattr(build, "in_its_agents_place"):  # every profile's registration calls this
            return

        @functools.wraps(build)
        def in_its_agents_place(*args: Any, **kwargs: Any) -> dict[str, str]:
            env = build(*args, **kwargs)
            for change in changes:
                change(env)
            return env

        in_its_agents_place.in_its_agents_place = True  # type: ignore[attr-defined]
        setattr(owner, last, in_its_agents_place)

    when_whole(module, "its-agents-place", put)


def _temp_folder(env: dict[str, str]) -> None:
    """Only where Hermes named the folder: one that the person or the system set stays."""
    from hermes_constants import SCRATCH_DIR_MARKER_ENV, SCRATCH_TMP_ENV_VARS, get_scratch_dir

    ours = os.environ.get(SCRATCH_DIR_MARKER_ENV)
    named = [name for name in SCRATCH_TMP_ENV_VARS if env.get(name)]
    if ours and named and all(env[name] == ours for name in named):
        env.update(dict.fromkeys(named, str(get_scratch_dir())))


def _terminal_settings(env: dict[str, str]) -> None:
    from terminal_backends.terminal_scope import get_terminal_scope
    from tools.code_execution_env import is_secret_env_name

    if (settings := get_terminal_scope()) is None:  # one agent alone: the program's own are its own
        return
    for name in [name for name in env if name.startswith("TERMINAL_")]:
        del env[name]
    env.update({name: str(value) for name, value in settings.items() if not is_secret_env_name(name)})
