"""Which of Hermes' own modules a first turn loaded one by one, kept so that the next start loads them in the quiet.

Nobody writes that list down: a hundred small files are first used in a turn, and which they are changes with each version.
The first message of a process notes what is loaded before it, the turn's end what came since, and the names are kept with
the version they belong to. Another version's are not used, so the first turn after an update loads them itself.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from agent_runtime.store.locations import derived_cache_dir
from agent_runtime.vocabulary import register_process_state, write_json_atomic

__layer__ = "stores"
__all__ = ["a_message_begins", "its_turn_is_over", "modules_first_turns_loaded"]

logger = logging.getLogger(__name__)
_FILE = "first_turn_modules.json"
#: The program's own folder. What a person installed beside it, or a plugin of theirs, is not taken from a file.
_PROGRAM = Path(__file__).resolve().parents[2]


class _First:
    """What was loaded as this process' first message came; empty once its turn is over."""

    before: frozenset[str] | None = None


def _forget() -> None:
    _First.before = None


register_process_state(__name__, _forget)


def a_message_begins() -> None:
    if _First.before is None:
        _First.before = frozenset(sys.modules)


def its_turn_is_over() -> None:
    """Keeps what the first turn loaded beside what earlier starts kept for this version; nothing is written where it found all."""

    before, _First.before = _First.before, frozenset()
    if not before:
        return
    try:
        if new := [name for name in set(sys.modules) - before if _is_our_own(name)]:
            write_json_atomic(derived_cache_dir() / _FILE, {
                "hermes": _version(), "modules": sorted({*modules_first_turns_loaded(), *new})})
    except Exception:
        logger.debug("what the first turn loaded was not kept", exc_info=True)


def modules_first_turns_loaded() -> list[str]:
    """Names alone, each of a file that lies in the program's folder under that very name."""

    try:
        kept = json.loads((derived_cache_dir() / _FILE).read_text(encoding="utf-8"))
        # MUTATION: use another version's and test_what_a_first_turn_loads_is_loaded_ahead_by_the_next_start finds them.
        named = kept["modules"] if kept["hermes"] == _version() else []
        return [name for name in named if isinstance(name, str) and _is_our_own(name)]
    except Exception:  # none yet, or one that cannot be read: the turn loads its modules itself
        return []


def _is_our_own(name: str) -> bool:
    # MUTATION: answer True and that test loads a module from elsewhere.
    parts = name.split(".")
    file = _PROGRAM.joinpath(*parts)
    return all(part.isidentifier() for part in parts) and (file.with_suffix(".py").is_file() or (file / "__init__.py").is_file())


def _version() -> str:
    from agent_runtime.build_identity import build_stamp
    from hermes_cli import __version__

    return f"{__version__} {build_stamp().commit}"
