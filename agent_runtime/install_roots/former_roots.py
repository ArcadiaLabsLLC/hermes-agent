"""Where a namespace lived before it moved, and which place a path stored back then means now.

``hermes namespace move`` appends the folder it copied from to ``former_roots`` in the namespace's own manifest. Stores
hold absolute paths into the account's folder (a clone, a brain, an agent's home), and stay as they were written: whoever
reads one asks :func:`path_here`, so a path of any former folder names the same place in this one, and a path that lies
anywhere else is the person's and comes back unchanged. Upstream code that reads its own stored paths can not ask; those
few are put right in the copy by the move's steps, with the same function. Stdlib only at import.
"""

from __future__ import annotations

import functools
import json
import os
from collections.abc import Iterable
from pathlib import Path, PurePath

from .namespace_layout import MANIFEST_NAME

__layer__ = "models"
__all__ = ["FORMER_ROOTS_KEY", "former_roots_after_move", "path_here", "place_in"]

FORMER_ROOTS_KEY = "former_roots"


def path_here(recorded: str, root: Path | None = None) -> str:
    """The place *recorded* means in *root* (this process's own Hermes root when not given): itself, unless it is a
    former folder of the namespace or lies in one."""

    if root is None:
        from hermes_constants import get_default_hermes_root

        root = Path(get_default_hermes_root())
    former = _former_roots(root / MANIFEST_NAME)
    return (place_in(recorded, former, root) or recorded) if former else recorded


def place_in(recorded: str, former: Iterable[str], root: PurePath) -> str | None:
    """Where *recorded* lies in *root* when it lies in one of *former*, else None. By the parts of the path, so a folder
    beside a former one whose name only begins the same is another one; a Windows path folds case and slashes."""

    path = type(root)(recorded)
    if ".." in path.parts:
        return None
    for old in former:
        # MUTATION: compare the text's beginning and test_only_what_lay_in_the_old_folder_moves moves a folder beside it.
        if path.is_relative_to(old):
            return str(root / path.relative_to(old))
    return None


def former_roots_after_move(held: object, old: Path, new: Path) -> list[str]:
    """The manifest's list once the namespace moved from *old* to *new*: *old* last, as its records spell it and with its
    links followed, and never the folder it is in now."""

    now = {str(new), os.path.realpath(new)}
    names = dict.fromkeys([*(held if isinstance(held, list) else ()), str(old), os.path.realpath(old)])
    return [name for name in names if isinstance(name, str) and name not in now]


def _former_roots(manifest: Path) -> tuple[str, ...]:
    try:
        stat = manifest.stat()
    except OSError:
        return ()
    return _roots_in(manifest, stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=8)
def _roots_in(manifest: Path, _mtime_ns: int, _size: int) -> tuple[str, ...]:
    try:
        held = json.loads(manifest.read_text(encoding="utf-8-sig")).get(FORMER_ROOTS_KEY)
    except (OSError, ValueError, AttributeError):
        return ()
    return tuple(name for name in held if isinstance(name, str)) if isinstance(held, list) else ()
