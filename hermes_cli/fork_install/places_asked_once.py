"""Where the program and the agents' homes really lie is worked out once a start, not two and a half thousand times.

``os.path.realpath`` looks at each folder of a path; Windows opens each of them, a second and a half of a start there.
Upstream and we ask it about the same hundred and fifty places for every agent, plugin, chat store and line of the log.
Held are our own fixed places alone: the program's files, the root, each agent's home,
and what lies directly in those (a chat store, the sign-ins). Any other path is asked as ever.
What is held is never an old answer: one look says each time whether the same folder still lies there, so a home that is
replaced or becomes a link is asked anew. A folder above a home that is swapped for a link is seen only at the end: before
any model has answered, so no agent acts on it.
It ends, and Python's own function is back, once the first message is with its model (a turn asks for these places
hundreds of times more) or :data:`HELD_FOR_S` have gone by. Stdlib only: it is in place before the program's own modules.
"""

from __future__ import annotations

import functools
import os
import stat
import sys
import time
from pathlib import Path

#: Long enough for a start on a slow computer, and for its first message.
HELD_FOR_S = 60.0

_PROGRAM = str(Path(__file__).resolve().parents[2])
#: What a launcher names its places by. Each is a folder whose ``profiles`` are agents' homes, or is one itself.
_NAMED_BY = ("HERMES_HOME", "HERMES_HEAD_HOME", "HERMES_DEPENDENCY_ROOT", "HERMES_NAMESPACES_DIR")


def _is_a_fixed_place(path: str) -> bool:
    if path.startswith(_PROGRAM) and path[len(_PROGRAM):len(_PROGRAM) + 1] in ("", os.sep):
        return True
    for variable in _NAMED_BY:
        if named := os.environ.get(variable):
            above = os.path.dirname(named)
            root = os.path.dirname(above) if os.path.basename(above) == "profiles" else named
            agents = os.path.join(root, "profiles")
            inside = os.path.dirname(path)
            # MUTATION: take whatever lies below the root and test_only_fixed_places_are_held finds more asked of it.
            if path in (root, named) or inside in (root, named, agents) or os.path.dirname(inside) == agents:
                return True
    return False


def _what_lies_there(path: str) -> tuple[int, int] | None:
    """Which folder or file. None for a link, whose end may move, and where it cannot be told: nothing is there, or the
    disk gives no numbers."""
    try:
        found = os.lstat(path)
    except OSError:
        return None
    a_link = stat.S_ISLNK(found.st_mode) or getattr(found, "st_reparse_tag", 0)
    return (found.st_dev, found.st_ino) if found.st_ino and not a_link else None


def start_is_over(until: float) -> bool:
    """And its first message is on its way, or *until* has come. Asked before most of the program is loaded."""
    messages = sys.modules.get("agent_runtime.vocabulary.stand_back")
    went = getattr(messages, "a_message_went", None)  # None while it loads
    return time.monotonic() > until or went is not None and went()


def hold_places_for_the_start() -> None:
    """Once a process that starts for Eternia, before the program's own modules."""
    ask = os.path.realpath
    if hasattr(ask, "__wrapped__"):
        return
    held: dict[str, tuple[tuple[int, int], str]] = {}
    until = time.monotonic() + HELD_FOR_S

    @functools.wraps(ask)
    def realpath(filename, *, strict=False):
        # MUTATION: never end it and test_places_are_held_until_the_first_message_went is told the old place.
        if start_is_over(until):
            held.clear()
            if os.path.realpath is realpath:
                os.path.realpath = ask
            return ask(filename, strict=strict)
        path = os.fspath(filename)
        if not isinstance(path, str) or path not in held and not _is_a_fixed_place(path):
            return ask(filename, strict=strict)
        there = _what_lies_there(path)
        # MUTATION: do not compare and test_a_home_that_leads_elsewhere_is_seen_at_once is told where it was.
        if there is not None and (known := held.get(path)) is not None and known[0] == there:
            return known[1]
        place = ask(filename, strict=strict)
        if there is not None:
            held[path] = there, place
        return place

    os.path.realpath = realpath
