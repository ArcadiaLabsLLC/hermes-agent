"""What an agent's code, its tool servers and a goal's checks are started with is that agent's own, in a program that runs
several agents.

Upstream gives both the program's own temp folder, which is another agent's or nobody's, and gives code the terminal
settings of the agent whose home the program was started in. A command in the terminal gets its agent's own already.
A goal's check runs as its own chat: with what its agent's terminal says of the chat and the turn, and else with what
upstream starts it with.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from agent_runtime.vocabulary import function_in, when_whole

__layer__ = "models"
__all__ = ["start_programs_in_their_agents_place"]


def start_programs_in_their_agents_place() -> None:
    _after("tools.code_execution_env", "_build_child_env", _terminal_settings, _temp_folder)
    _after("tools.mcp.transport", "_build_safe_env", _temp_folder)
    when_whole("hermes_cli.goals.manager", "checks-in-their-chat", _run_checks_in_their_chat, wait=True)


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


def _run_checks_in_their_chat(goals: Any) -> None:
    manager, last, check, _wrapper = function_in(goals, "GoalManager._check_gates")
    if hasattr(check, "in_its_chat"):
        return
    owner, name, build, _wrapper = function_in(goals, "_gate_env")

    @functools.wraps(check)
    def in_its_chat(self: Any) -> Any:
        from gateway.session_context import scoped_current_session_id, session_context_engaged

        # A program with one chat, in a person's terminal, binds none: its checks are started as before.
        with scoped_current_session_id(self.session_id if session_context_engaged() else None):
            return check(self)

    @contextmanager
    def environment(gate: Any) -> Iterator[dict[str, str] | None]:
        with build(gate) as env:
            yield _as_in_its_chats_terminal(env)

    in_its_chat.in_its_chat = True  # type: ignore[attr-defined]
    setattr(owner, name, environment)
    setattr(manager, last, in_its_chat)


#: What names a chat and its turn to a command begins so, the turn's token too.
_OF_THE_CHAT = "HERMES_SESSION_"


def _as_in_its_chats_terminal(env: dict[str, str] | None) -> dict[str, str] | None:
    from agent.turn_lineage import mark_turn_child_env
    from gateway.session_context import session_context_engaged
    from terminal_backends.local import build_subprocess_env

    if not session_context_engaged():
        return env
    own = dict(os.environ if env is None else env)
    of_the_chat = {name: own.pop(name) for name in list(own) if name.startswith(_OF_THE_CHAT)}
    terminal = build_subprocess_env(base=of_the_chat)
    own.update({name: value for name, value in terminal.items() if name.startswith(_OF_THE_CHAT)})
    return mark_turn_child_env(own)
