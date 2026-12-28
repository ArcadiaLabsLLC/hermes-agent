"""One changed path's diff, as both git backends answer it: the ``HEAD`` blob against the file.

The port's ``diff`` verb (``git_port.SyncGit.diff``) is PATH-SCOPED (Eternia plan
``docs/embedded_hermes/planned/PHONE_PROJECT_FOLDERS_FILE_TREE_2026-11-21.md`` §5, row
``MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER``): status names the changed
paths, and diff reads only those, so it costs the same on a 16k-file repository as on a small
one (measured 4 ms on the emulator), where a whole-tree diff took twenty seconds.

Each backend reads the ``HEAD`` side its own way (``git_dulwich`` from objects, ``git_binary``
with ``git cat-file``); the working side and the rendering are this module's, so the two
answer byte for byte the same. Pure: no process, no git.
"""

from __future__ import annotations

import difflib
import json
import os
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path

__layer__ = "stores"
__all__ = ["MAX_SIDE_BYTES", "SHOWN_FILES", "changed_files", "PathDiff", "path_diff", "readable_diff", "shown_diff",
           "working_bytes"]

#: The most bytes either side may hold (the rule spec's ``max_read_bytes``); a larger side is ``too_large``.
MAX_SIDE_BYTES = 5 * 1024 * 1024
#: A NUL in this many leading bytes makes a side binary (the rule spec's ``binary_probe_bytes``).
_BINARY_PROBE = 8192
_CONTEXT_LINES = 3
#: What one skill's row shows of its change; the rest is in the skill's folder.
SHOWN_FILES, _SHOWN_CHARS = 20, 20_000
#: The most line pairs :func:`readable_diff` lets ``difflib`` try in one pass (about a second); past it a file is ``too_large``.
_MOST_PAIRS = 2_000_000


@dataclass(frozen=True, slots=True)
class PathDiff:
    """One path's change from ``HEAD`` to the working tree.

    ``change``: ``added`` (no ``HEAD`` side), ``deleted`` (no working side), ``modified`` or
    ``unchanged``. ``body``: ``text`` (``text`` holds a unified diff, empty when unchanged),
    ``binary`` (a NUL in either side's head), ``too_large`` (a side over ``MAX_SIDE_BYTES``)
    or ``not_text`` (a side that is not UTF-8); only ``text`` carries a diff."""

    path: str
    change: str
    body: str
    text: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "change": self.change, "body": self.body, "text": self.text}


def shown_diff(rows: Iterable[PathDiff]) -> list[dict[str, str]]:
    """The first of ``rows`` as a screen shows them; a text past what one skill may show is ``too_large``."""
    shown, room = [], _SHOWN_CHARS
    for row in islice(rows, SHOWN_FILES):
        if len(row.text) > room:
            row = replace(row, body="too_large", text="")
        room -= len(row.text)
        shown.append(row.as_dict())
    return shown


def changed_files(old: Path, new: Path, paths: Iterable[str]) -> Iterator[PathDiff]:
    """Each of ``paths`` as it goes from the folder ``old`` to the folder ``new``."""
    return (path_diff(path, working_bytes(old, path), working_bytes(new, path)) for path in paths)


def working_bytes(repo: Path, path: str) -> bytes | None:
    """The working tree's side of ``path``: a file's bytes, a symlink's target (as git stores it), else None.

    Reads at most ``MAX_SIDE_BYTES + 1`` bytes, so an oversized file is seen as one without reading it all.
    A symlink is never followed: its side is the link text, the blob git keeps for it."""

    local = Path(repo).joinpath(*path.split("/"))
    if os.path.islink(local):
        return os.fsencode(os.readlink(local))
    if not local.is_file():
        return None
    with open(local, "rb") as handle:
        return handle.read(MAX_SIDE_BYTES + 1)


def _lines(data: bytes) -> list[str]:
    return data.decode("utf-8").splitlines(keepends=True)


def _unified(path: str, old: bytes | None, new: bytes | None) -> str:
    before, after = _lines(old or b""), _lines(new or b"")
    rows: list[str] = []
    for line in difflib.unified_diff(before, after, f"a/{path}" if old is not None else "/dev/null",
                                     f"b/{path}" if new is not None else "/dev/null", n=_CONTEXT_LINES):
        if line.endswith("\n"):
            rows.append(line)
        else:
            rows.append(line + "\n\\ No newline at end of file\n")
    return "".join(rows)


def path_diff(path: str, old: bytes | None, new: bytes | None) -> PathDiff:
    """``path``'s diff from its ``HEAD`` side ``old`` to its working side ``new`` (None: absent)."""

    if old is None and new is None:
        raise ValueError(f"neither HEAD nor the working tree holds {path!r}")
    change = "added" if old is None else "deleted" if new is None else "modified" if old != new else "unchanged"
    sides = [side for side in (old, new) if side is not None]
    if any(len(side) > MAX_SIDE_BYTES for side in sides):
        return PathDiff(path, change, "too_large")
    if any(b"\x00" in side[:_BINARY_PROBE] for side in sides):
        return PathDiff(path, change, "binary")
    try:
        text = "" if change == "unchanged" else _unified(path, old, new)
    except UnicodeDecodeError:
        return PathDiff(path, change, "not_text")
    return PathDiff(path, change, "text", text)


def readable_diff(path: str, old: bytes | None, new: bytes | None) -> PathDiff:
    """:func:`path_diff` for a person: a JSON file somebody stored on one line is compared one value a line, its keys
    in order, and a pair of texts that would take ``difflib`` too long is ``too_large``."""

    if path.endswith(".json"):
        # MUTATION: leave this out and test_each_waiting_file_is_listed_and_diffed_as_the_publish_would_send_it reddens.
        old, new = _spread_json(old, new)
    if old is not None and new is not None and _pairs(old, new) > _MOST_PAIRS:
        return PathDiff(path, "modified", "too_large")
    return path_diff(path, old, new)


def _spread_json(old: bytes | None, new: bytes | None) -> tuple[bytes | None, bytes | None]:
    sides = [side for side in (old, new) if side is not None]
    if any(len(side) > MAX_SIDE_BYTES for side in sides) or all(b"\n" in side.strip() for side in sides):
        return old, new
    try:
        old, new = (None if side is None else (json.dumps(json.loads(side), indent=2, sort_keys=True, ensure_ascii=False)
                                               + "\n").encode() for side in (old, new))
    except (ValueError, RecursionError):
        pass
    return old, new


def _pairs(old: bytes, new: bytes) -> int:
    """How many equal line pairs ``difflib`` looks at in its first pass (it skips the lines it calls popular)."""

    before, after = old.splitlines(), Counter(new.splitlines())
    lines = after.total()
    popular = lines // 100 + 1 if lines >= 200 else lines
    return sum(count for line in before if (count := after[line]) <= popular)
