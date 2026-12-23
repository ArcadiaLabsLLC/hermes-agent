"""Upstream's guard against the real Hermes home (``tests/home_io_guard.py``), with the same verdicts at a tenth of the
price. Every file call of a test asks it, and it took half of all processor time in the tests of the session owner: 75 us
a call, most of it ``os.path.realpath``, which looks at each folder on the way through the guard's own wrappers. Here the
kernel resolves the path in one step (Linux), and what only follows from PATH, the roots and the interpreter is kept.

It stands in for one text of upstream's file, by its hash (:func:`stand_in`): when a sync changes that, upstream's own
check runs again, slower, until this file is brought in line and :data:`STANDS_IN_FOR` with it. ``test_quick_home_guard``
asks both the same questions.
"""

from __future__ import annotations

import hashlib
import os
import sys
from functools import lru_cache
from pathlib import Path

from tests import home_io_guard as upstream

STANDS_IN_FOR = "ef0ad19b8b98a0df978140247eda91cf5ca809de44a7e65812eebb512424b000"
UPSTREAMS_CHECK = upstream.HomeIOGuard.check


def _interpreters_own() -> tuple[str, ...]:
    """The folders of the running interpreter, of what it imports and of this checkout: no state of a home they lie in."""
    prefixes = {Path(at).resolve() for at in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix)}
    # A generation of the package manager's: the folder around its venv is the installation too.
    around = {at.parent for at in (Path(sys.prefix).resolve(), Path(sys.exec_prefix).resolve())
              if at.name in ("venv", ".venv") and at.parent.parent.name in ("environments", "test-environment")}
    imported = {Path(at).resolve() for at in sys.path if at and Path(at).name in ("site-packages", "dist-packages")}
    return tuple(str(at) for at in prefixes | around | imported | {Path(upstream.__file__).resolve().parent.parent})


def _starts(folders) -> tuple[str, ...]:
    return tuple(folder if folder == "/" else folder + "/" for folder in folders)


def _way_to(folders) -> frozenset[str]:
    """Each folder and all above it."""
    return frozenset(str(at) for folder in folders for at in (Path(folder), *Path(folder).parents))


_PREFIXES = _interpreters_own()
_PREFIX_STARTS, _WAY_TO_PREFIXES = _starts(_PREFIXES), _way_to(_PREFIXES)


@lru_cache(maxsize=8)
def _as_text(roots: tuple) -> tuple[tuple[str, ...], tuple[str, ...]]:
    texts = tuple(os.fspath(root) for root in roots)
    return texts, _starts(texts)


@lru_cache(maxsize=8)
def _from_here(path: str) -> bool:
    """Whether an entry of this PATH depends on the folder the process is in."""
    return any(entry and not os.path.isabs(entry) for entry in path.split(":"))


@lru_cache(maxsize=8)
def _way_to_commands(path: str, cwd: str | None) -> tuple[frozenset[str], frozenset[str]]:
    entries = frozenset(os.path.normpath(os.path.join(cwd or "", entry)) for entry in path.split(":") if entry)
    return entries, _way_to(entries)


def _where_it_leads(absolute: str) -> str:
    """``os.path.realpath(absolute)``. The originals of ``posix``: a test may have replaced those of ``os``."""
    import posix

    folder, name = absolute, ""
    try:
        try:
            held = posix.open(absolute, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            try:
                posix.lstat(absolute)
            except FileNotFoundError:  # nothing there, and no link to a missing file: its folder, then its name
                folder, name = os.path.split(absolute)
                held = posix.open(folder, os.O_PATH | os.O_CLOEXEC)
            else:
                return os.path.realpath(absolute)
        try:
            found = posix.readlink(f"/proc/self/fd/{held}")
        finally:
            posix.close(held)
    except OSError:
        return os.path.realpath(absolute)
    if not found.startswith("/") or found.endswith(" (deleted)"):
        return os.path.realpath(absolute)
    return os.path.join(found, name) if name else found


def check(self, value, *, dir_fd=None, metadata=False, destructive=False):
    if value is None or isinstance(value, int) or getattr(self.checking, "active", False):
        return
    self.checking.active = True
    try:
        candidate = os.fsdecode(value)
        if candidate.startswith("~"):
            try:
                candidate = os.fspath(Path(candidate).expanduser())
            except Exception:  # a test's own expanduser: the path as it is, then
                pass
        if dir_fd is not None and not os.path.isabs(candidate):
            parent = self.directories.get(dir_fd)
            if parent is None:
                raise AssertionError("TEST BUG: untracked dir_fd in guarded filesystem I/O")
            candidate = os.path.join(os.fspath(parent), candidate)
        absolute = os.path.abspath(candidate)
        if metadata and (absolute == "/proc" or absolute.startswith("/proc/")):
            return
        resolved = self._refuse_installed_app_change(value, absolute) if destructive else None
        roots, root_starts = _as_text(tuple(self.roots()))
        if metadata:
            if absolute in roots or absolute in _WAY_TO_PREFIXES:
                return
            path = os.environ.get("PATH", "")
            commands, way = _way_to_commands(path, os.getcwd() if _from_here(path) else None)
            if absolute in way or os.path.dirname(absolute) in commands:
                return
        if absolute in _PREFIXES or absolute.startswith(_PREFIX_STARTS):
            return
        # The path as it is named first: resolving must not look into a protected tree to learn that it was forbidden.
        if absolute in roots or absolute.startswith(root_starts):
            self.refuse(value)
        if resolved is None:
            resolved = _where_it_leads(absolute)
        if metadata and resolved in roots:
            return
        if resolved in _PREFIXES or resolved.startswith(_PREFIX_STARTS):
            return
        if resolved in roots or resolved.startswith(root_starts):
            self.refuse(value)
    finally:
        self.checking.active = False


def stand_in() -> bool:
    """Put :func:`check` in for upstream's, where it is the text this was written after."""
    text = hashlib.sha256(Path(upstream.__file__).read_bytes()).hexdigest()
    if not sys.platform.startswith("linux") or text != STANDS_IN_FOR or not os.path.isdir("/proc/self/fd"):
        return False
    upstream.HomeIOGuard.check = check
    return True
