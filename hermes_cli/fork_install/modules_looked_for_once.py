"""A start loads two and a half thousand modules, and Python looks at the disk more than three times for each.

It asks whether the folder has changed, for each module again; whether the file is there; and, a moment later, the same
file once more for its age. Each look costs Windows ten times what it costs here. For the length of a start the folders
of the program and its libraries are looked at once, and the second look at a file takes the first one's answer. Any
other folder is looked at as ever, an agent's own plugins among them. A library that is installed meanwhile is found by
whoever calls ``importlib.invalidate_caches``, as Python asks for anyway. Python keeps ``_path_stat`` apart for this
purpose, its own words. Stdlib only.
"""

from __future__ import annotations

import importlib._bootstrap_external as files
import os
import sys
import threading
import time
from pathlib import Path

#: As for the places (``places_asked_once``).
HELD_FOR_S = 60.0
#: The Pythons it was tried with. Another one looks as it always did.
TRIED_WITH = ((3, 14),)
_A_FOLDER, _KIND = 0o040000, 0o170000


def _where_our_code_lies() -> tuple[str, ...]:
    roots = {str(Path(__file__).resolve().parents[2]), os.path.dirname(os.__file__), sys.prefix, sys.base_prefix}
    return tuple(root.rstrip(os.sep) + os.sep for root in roots)


def look_for_modules_once() -> None:
    """Once a process that starts for Eternia, before the program's own modules."""
    from agent_runtime.observability import when_reached

    look = files._path_stat
    if sys.version_info[:2] not in TRIED_WITH or hasattr(look, "looks"):
        return
    folders: dict[str, os.stat_result] = {}
    last = threading.local()
    ours, until = _where_our_code_lies(), time.monotonic() + HELD_FOR_S

    def looked(path):
        # MUTATION: never end it and test_python_looks_for_modules_as_ever_afterwards finds no new file.
        if time.monotonic() > until or when_reached("can send") is not None:
            folders.clear()
            if files._path_stat is looked:
                files._path_stat = look
            return look(path)
        if (known := folders.get(path)) is not None:
            return known
        before, last.file = getattr(last, "file", None), None
        if before is not None and before[0] == path:
            return before[1]
        found = look(path)
        if (found.st_mode & _KIND) != _A_FOLDER:
            last.file = path, found
        # MUTATION: hold every folder and test_a_folder_of_an_agents_own_is_looked_at_each_time misses its new module.
        elif (path + os.sep).startswith(ours):
            folders[path] = found
        return found

    looked.looks = look
    files._path_stat = looked
