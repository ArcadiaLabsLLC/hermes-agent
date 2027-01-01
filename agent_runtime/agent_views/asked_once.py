"""The original's own answers about folders and the running gateway, each worked out once per question.

Inside :func:`~agent_runtime.vocabulary.one_reading` only; anybody else's call goes straight through. Asked per agent, "is
its gateway running?" works out the same few real paths dozens of times, a look at the disk for each folder of each, and at
each look another thread may take over: with three chats at work a list waited its way through hundreds of them.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import cache, partial, wraps
from pathlib import Path
from types import ModuleType
from typing import Any

from agent_runtime.vocabulary import in_one_reading, read_once, real_path, register_process_state, when_whole

__layer__ = "stores"
__all__ = ["ask_once_per_question"]

#: Module -> functions that only look: at a folder, or at a process by its number.
_ASKED = {
    "gateway.status": ("_canonical_hermes_home", "_get_process_start_time", "_pid_exists", "_read_process_cmdline"),
    "hermes_cli.profiles": ("named_profile_is_live",),
    "gateway.runtime_ownership": ("canonical_home",),
    "gateway.host_topology": ("host_gateway_topology",),
}
#: The two that are ``Path(...).expanduser().resolve()``, with folders they have in common looked at once.
_HOMES: dict[str, Callable[[Path | str], Path]] = {
    "_canonical_hermes_home": lambda path: Path(real_path(Path(path).expanduser())),
    "canonical_home": lambda path: Path(os.path.normcase(real_path(Path(path).expanduser()))),
}


@cache
def ask_once_per_question() -> None:
    """Put it in place, whenever those modules load."""

    for module, names in _ASKED.items():
        when_whole(module, "once-per-question", partial(_wrap, names=names))
    when_whole("hermes_constants", "a-root-for-each-home", _keep_a_root_for_each_home)
    when_whole("pm.paths", "one-program-folder", _keep_the_programs_folder)


def _keep_the_programs_folder(paths: ModuleType) -> None:
    """Where this program's own code lies is where it lay when it was loaded; a turn and a list ask dozens of times."""

    if hasattr(paths.repo_root, "__wrapped__"):
        return
    paths.repo_root = cache(paths.repo_root)
    where = cache(lambda _told, root, ask=paths.install_stamp_path: ask(root))

    # MUTATION: leave HERMES_INSTALL_ROOT out and test_where_the_programs_stamp_lies_is_worked_out_once is told the old place.
    @wraps(paths.install_stamp_path)
    def install_stamp_path(project_root: Path) -> Path:
        return where(os.environ.get("HERMES_INSTALL_ROOT"), Path(project_root))

    paths.install_stamp_path = install_stamp_path


_ROOTS: dict[tuple[str, str], Path] = {}
_ROOTS_KEPT = 64
register_process_state(__name__, _ROOTS.clear, holds=("_ROOTS",))


def _keep_a_root_for_each_home(constants: ModuleType) -> None:
    """The original remembers the root of the home it was asked about last. Where the chats of every agent run beside the
    lists, each asks about another home than the one before it, and every time the real paths are worked out anew."""

    ask = constants._hermes_root_of
    if hasattr(ask, "__wrapped__"):
        return

    @wraps(ask)
    def remembered(native_home: Path, env_path: Path | None) -> Path:
        # MUTATION: ask each time and test_the_root_of_each_home_is_worked_out_once counts one per question.
        if (root := _ROOTS.get(key := (str(native_home), str(env_path)))) is None:
            root = ask(native_home, env_path)
            if len(_ROOTS) >= _ROOTS_KEPT:
                _ROOTS.clear()
            _ROOTS[key] = root
        return root

    constants._hermes_root_of = remembered


def _wrap(module: ModuleType, names: tuple[str, ...]) -> None:
    for name in names:
        ask = vars(module)[name]
        if not hasattr(ask, "__wrapped__"):
            setattr(module, name, _once(ask))


def _once(ask: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(ask)
    def asked(*about: Any, **named: Any) -> Any:
        if named or not in_one_reading():
            return ask(*about, **named)
        from hermes_constants import get_hermes_home

        look = _HOMES.get(ask.__name__, ask)
        return read_once((ask.__module__, ask.__name__, str(get_hermes_home()), *map(str, about)), lambda: look(*about))

    return asked
