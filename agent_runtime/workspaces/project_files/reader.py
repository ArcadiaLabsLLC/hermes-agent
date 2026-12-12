"""hermes' direct reader of a project folder: ``tree``, ``read`` and ``grep`` under the spec.

Every function takes the folder's ``root`` (a path the caller registered, never one a remote
caller gave) and a root-relative request path under the spec's grammar
(:func:`agent_runtime.workspaces.project_files.paths.parse_path`). Confinement is :func:`resolve_within_root`:
the path is resolved through every symlink and refused ``outside_root`` when it leaves the
canonical root. A walk lists a symlink as ``{"kind": "link"}`` and never follows it. Every
refusal is a :class:`ProjectFileRefusal`; every reply is the spec's JSON shape, the same as
Eternia's ``ProjectFolderReader`` gives for the same case.

No process is started and nothing is written: the module is safe on a phone, where hermes
runs in Eternia's process.
"""

from __future__ import annotations

__layer__ = "stores"

import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass

from agent_runtime.workspaces.project_files.ignore import SkipRules
from agent_runtime.workspaces.project_files.paths import is_never_listed, parse_path
from agent_runtime.workspaces.project_files.patterns import Deadline, LinePattern, NameGlob
from agent_runtime.workspaces.project_files.replies import LineMatcher, decode_text, grep_lines, looks_binary, page, read_reply, read_revision
from agent_runtime.workspaces.project_files.rules import DEFAULT_DEPTH, MAX_DEPTH, MAX_ENTRIES, MAX_MATCHES, MAX_READ_BYTES, NEVER_LISTED, ProjectFileRefusal

_UNBOUNDED = 1 << 30


@dataclass(frozen=True)
class _Folder:
    actual: str
    relative: str
    skip: SkipRules


def resolve_within_root(root: str, relative: str) -> str | None:
    """``relative`` under the canonical ``root``, every symlink resolved; None when it leaves.

    Raises ``OSError`` when nothing is at the path.
    """

    actual = os.path.realpath(os.path.join(root, relative), strict=True)
    if actual == root or actual.startswith(root.rstrip(os.sep) + os.sep):
        return actual
    return None


def _canonical_root(root: str) -> str:
    if not isinstance(root, str) or not os.path.isabs(root):
        raise ProjectFileRefusal("invalid_path", "the root must be an absolute folder")
    try:
        actual = os.path.realpath(root, strict=True)
    except OSError:
        raise ProjectFileRefusal("not_found", "the root folder is not there") from None
    if not os.path.isdir(actual):
        raise ProjectFileRefusal("not_found", "the root is not a folder")
    return actual


def _resolve_in_root(base: str, segments: tuple[str, ...]) -> str:
    shown = "/".join(segments)
    if is_never_listed(segments):
        raise ProjectFileRefusal("ignored", f".git is never listed or read: {shown}")
    if not segments:
        return base
    try:
        actual = resolve_within_root(base, os.path.join(*segments))
    except OSError:
        raise ProjectFileRefusal("not_found", f"nothing at {shown}") from None
    if actual is None:
        raise ProjectFileRefusal("outside_root", f"the path leads outside the root: {shown}")
    if actual != base and any(part in NEVER_LISTED
                              for part in os.path.relpath(actual, base).split(os.sep)):
        raise ProjectFileRefusal("ignored", f"the path leads into .git: {shown}")
    return actual


def _skip_rules_of(base: str) -> SkipRules:
    """The root's ``.gitignore``: a plain file within the cap and UTF-8, else no rules."""

    try:
        data = _file_bytes(base, os.path.join(base, ".gitignore"), ".gitignore")
        return SkipRules.parse(data.decode("utf-8"))
    except (ProjectFileRefusal, UnicodeDecodeError):
        return SkipRules()


def _listed_folder(root: str, path: str | None) -> _Folder:
    segments = parse_path(path)
    base = _canonical_root(root)
    actual = _resolve_in_root(base, segments)
    if not os.path.isdir(actual):
        raise ProjectFileRefusal("not_a_directory", f"not a folder: {'/'.join(segments)}")
    return _Folder(actual, "/".join(segments), _skip_rules_of(base))


def _walk_project_folder(folder: _Folder, actual: str, relative: str, depth: int,
          add: Callable[[dict], None], deadline: Deadline | None = None) -> None:
    with os.scandir(actual) as scan:
        children = sorted(scan, key=lambda entry: entry.name)
    for child in children:
        if deadline is not None:
            deadline.check()
        path = f"{relative}/{child.name}" if relative else child.name
        if child.is_symlink():
            if not folder.skip.skips(path, is_directory=False):
                add({"path": path, "kind": "link"})
        elif child.is_dir(follow_symlinks=False):
            if folder.skip.skips(path, is_directory=True):
                continue
            add({"path": path, "kind": "dir"})
            if depth > 1:
                _walk_project_folder(folder, child.path, path, depth - 1, add, deadline)
        elif child.is_file(follow_symlinks=False):
            if not folder.skip.skips(path, is_directory=False):
                add({"path": path, "kind": "file", "size": child.stat(follow_symlinks=False).st_size})


def _name(entry: dict) -> str:
    return entry["path"].rsplit("/", 1)[-1]


def tree_entries(root: str, path: str | None = None, *, depth: int = DEFAULT_DEPTH,
                 glob: str | None = None, deadline: Deadline | None = None) -> tuple[str, list[dict]]:
    """``(the listed folder's relative path, every entry under it to depth)``, pre-order, unpaged.

    With ``glob``, every file beneath the folder at any depth whose name matches it, files only,
    under ``deadline`` (a fresh one when None).
    """

    if not isinstance(depth, int) or isinstance(depth, bool) or not 1 <= depth <= MAX_DEPTH:
        raise ProjectFileRefusal("bad_argument", f"depth must be 1-{MAX_DEPTH}, not {depth!r}")
    names = None if glob is None else NameGlob.parse(glob)
    folder = _listed_folder(root, path)
    entries: list[dict] = []
    if names is None:
        _walk_project_folder(folder, folder.actual, folder.relative, depth, entries.append)
        return folder.relative, entries

    def add(entry: dict) -> None:
        if entry["kind"] == "file" and names.matches(_name(entry)):
            entries.append(entry)

    _walk_project_folder(folder, folder.actual, folder.relative, _UNBOUNDED, add,
                         deadline or Deadline())
    return folder.relative, entries


def search_header(header: dict, glob: str | None, wildcard: bool = False) -> dict:
    """``header`` with the reply's echo of a ``glob`` and of ``wildcard: true``, when given."""

    return {**header, **({"glob": glob} if glob is not None else {}),
            **({"wildcard": True} if wildcard else {})}


def tree(root: str, path: str | None = None, *, depth: int = DEFAULT_DEPTH, glob: str | None = None,
         offset: int = 0) -> dict:
    """The entries under ``path`` (the root when None) to ``depth``, pre-order; with ``glob``, matching files."""

    relative, entries = tree_entries(root, path, depth=depth, glob=glob)
    return page(search_header({"path": relative}, glob), "entries", entries, offset, MAX_ENTRIES)


def _open_at_path(actual: str) -> int:
    """Open a canonical POSIX path from its filesystem anchor, one pinned directory at a time."""
    components = actual.split(os.sep)[1:]
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    directory = os.open(os.sep, directory_flags)
    try:
        for part in components[:-1]:
            child = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(components[-1], _open_flags(), dir_fd=directory)
    finally:
        os.close(directory)


def _opened_path(descriptor: int) -> str:
    """Ask the operating system about the open object instead of resolving its old name."""
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        final_path = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        final_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
        final_path.restype = wintypes.DWORD
        handle = msvcrt.get_osfhandle(descriptor)
        needed = final_path(handle, None, 0, 0)
        if not needed:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_unicode_buffer(needed)
        size = final_path(handle, buffer, needed, 0)
        if not size or size >= needed:
            raise OSError("cannot verify the opened file path")
        return buffer.value
    if sys.platform in ("darwin", "ios"):
        import fcntl

        return os.fsdecode(fcntl.fcntl(descriptor, getattr(fcntl, "F_GETPATH", 50),
                                       bytes(1024)).split(b"\0", 1)[0])
    return os.readlink(f"/proc/self/fd/{descriptor}")


def _without_windows_prefix(path: str) -> str:
    if os.name != "nt":
        return path
    if path[:8].upper() == "\\\\?\\UNC\\":
        return "\\\\" + path[8:]
    return path.removeprefix("\\\\?\\")


def _file_bytes(base: str, actual: str, shown: str) -> bytes:
    """Return bounded bytes from a verified regular file, including ignore-file reads."""
    try:
        # Windows does not have directory-relative os.open. The leaf must be the
        # file we saw and the opened handle must still name the canonical path.
        seen = os.lstat(actual) if os.name == "nt" else None
        if seen is not None and not stat.S_ISREG(seen.st_mode):
            raise ProjectFileRefusal("not_a_file", f"not a file: {shown}")
        fd = os.open(actual, _open_flags()) if seen is not None else _open_at_path(actual)
    except (OSError, ValueError):
        raise ProjectFileRefusal("not_found", f"nothing readable at {shown}") from None

    try:
        status = os.fstat(fd)
        if not stat.S_ISREG(status.st_mode):
            raise ProjectFileRefusal("not_a_file", f"not a file: {shown}")
        if seen is not None and not os.path.samestat(status, seen):
            raise ProjectFileRefusal("outside_root", f"the opened file changed: {shown}")
        try:
            opened = _opened_path(fd)
        except OSError:
            raise ProjectFileRefusal("outside_root", f"cannot verify the opened file: {shown}") from None
        opened = _without_windows_prefix(opened)
        expected = _without_windows_prefix(actual)
        if os.path.normcase(opened) != os.path.normcase(expected):
            raise ProjectFileRefusal("outside_root", f"the opened file changed: {shown}")
        relative = os.path.relpath(opened, _without_windows_prefix(base))
        if is_never_listed(tuple(relative.split(os.sep))):
            raise ProjectFileRefusal("ignored", f"the path leads into .git: {shown}")
        if status.st_size > MAX_READ_BYTES:
            raise ProjectFileRefusal("too_large", f"the file is over {MAX_READ_BYTES} bytes: {shown}")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            data = handle.read(MAX_READ_BYTES + 1)
    except OSError:
        raise ProjectFileRefusal("not_found", f"cannot read {shown}") from None
    finally:
        os.close(fd)
    if len(data) > MAX_READ_BYTES:
        raise ProjectFileRefusal("too_large", f"the file is over {MAX_READ_BYTES} bytes: {shown}")
    return data


def read(root: str, path: str, *, offset: int = 0, expected_revision: str | None = None,
         pinned_root: bool = False) -> dict:
    """Read one page from a regular file, checking an optional prior content revision."""
    segments = parse_path(path)
    shown = "/".join(segments)
    base = _canonical_root(root)
    if pinned_root and os.path.normcase(root) != os.path.normcase(base):
        raise ProjectFileRefusal("outside_root", "the agent’s bound folder moved")
    actual = _resolve_in_root(base, segments)
    data = _file_bytes(base, actual, shown)
    revision = read_revision(data, expected_revision)
    if looks_binary(data):
        raise ProjectFileRefusal("binary", f"the file is binary: {shown}")
    return read_reply(shown, len(data), decode_text(data, shown), offset, revision=revision)


#: ``os.O_NOFOLLOW`` where the platform has it (every POSIX one); 0 on Windows, where
#: :func:`read_regular_file` pins the opened file to what ``lstat`` saw instead.
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _open_flags() -> int:
    # O_NONBLOCK: a FIFO swapped in since the walk opens at once (and fstat refuses it) instead of
    # blocking past the deadline. O_BINARY: Windows' raw bytes. Each is 0 where the platform lacks it.
    # MUTATION: drop O_NOFOLLOW and a file swapped for a link out of the root is read
    # (test_agent_files: test_a_file_swapped_for_a_link_after_the_walk_is_never_read).
    # MUTATION: drop O_NONBLOCK and a file swapped for a FIFO blocks the grep
    # (test_agent_files: test_a_file_swapped_for_a_fifo_after_the_walk_never_blocks_the_grep).
    return (os.O_RDONLY | _NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0))


def read_regular_file(path: str) -> bytes | None:
    """The bytes of the regular file at ``path`` (at most ``MAX_READ_BYTES``), never through a link.

    None when it is not a regular file NOW — a link, FIFO, device or folder swapped in since the walk
    saw a file — when it is over the cap, or when it cannot be opened. The walk's own check is a
    moment earlier than the open; this is the one that holds. Without ``O_NOFOLLOW`` (Windows) a link
    is refused by ``lstat`` and the opened file must be the very file ``lstat`` saw.
    """

    seen = None
    try:
        if not _NOFOLLOW:
            seen = os.lstat(path)
            # MUTATION: skip this refusal (and the pin below) and, on Windows, a file swapped for a link
            # is followed (test_agent_files: test_without_o_nofollow_a_swapped_link_is_still_never_read).
            if not stat.S_ISREG(seen.st_mode):
                return None
        handle = os.open(path, _open_flags())
    except OSError:  # ELOOP: the last part is a link; ENXIO and the rest: nothing readable here
        return None
    with os.fdopen(handle, "rb") as opened:
        status = os.fstat(opened.fileno())
        if not stat.S_ISREG(status.st_mode) or status.st_size > MAX_READ_BYTES:
            return None
        # MUTATION: drop the pin and a link swapped in between lstat and open is followed
        # (test_agent_files: test_without_o_nofollow_a_link_swapped_in_after_lstat_is_never_read).
        if seen is not None and (status.st_dev, status.st_ino) != (seen.st_dev, seen.st_ino):
            return None
        data = opened.read(MAX_READ_BYTES + 1)
    return None if len(data) > MAX_READ_BYTES else data


def grep_matches(root: str, pattern: str, path: str | None = None, *, glob: str | None = None,
                 wildcard: bool = False, deadline: Deadline | None = None, context: int = 0,
                 matcher: LineMatcher | None = None) -> tuple[str, list[dict]]:
    """``(the searched folder's relative path, every line the pattern matches)``, unpaged.

    The pattern is literal, or a line wildcard with ``wildcard``; ``glob`` keeps the files whose
    name matches. The walk and every line ask ``deadline`` (a fresh one when None). ``context``
    lines around each match ride on it (:func:`replies.grep_lines`). ``matcher`` replaces the
    pattern's own literal or wildcard matcher: a phone's ``search_files`` hands its regex matcher
    here; the spec's ``grep`` verb (and so ``runtime.agent.files.grep``) never does. Every file is
    read through :func:`read_regular_file`.
    """

    matcher = matcher or LinePattern.parse(pattern, wildcard=wildcard)
    names = None if glob is None else NameGlob.parse(glob)
    deadline = deadline or Deadline()
    folder = _listed_folder(root, path)
    files: list[dict] = []

    def add(entry: dict) -> None:
        if entry["kind"] == "file" and (names is None or names.matches(_name(entry))):
            files.append(entry)

    _walk_project_folder(folder, folder.actual, folder.relative, _UNBOUNDED, add, deadline)
    prefix = len(folder.relative) + 1 if folder.relative else 0
    matches: list[dict] = []
    for entry in files:
        deadline.check()
        if entry["size"] > MAX_READ_BYTES:
            continue
        local = os.path.join(folder.actual, *entry["path"][prefix:].split("/"))
        data = read_regular_file(local)
        if data is None or looks_binary(data):
            continue
        try:
            text = decode_text(data, entry["path"])
        except ProjectFileRefusal:
            continue
        matches.extend(grep_lines(entry["path"], text, matcher, deadline, context))
    return folder.relative, matches


def grep(root: str, pattern: str, path: str | None = None, *, glob: str | None = None,
         wildcard: bool = False, offset: int = 0) -> dict:
    """Every line ``pattern`` matches in the text files under ``path`` whose name ``glob`` matches."""

    relative, matches = grep_matches(root, pattern, path, glob=glob, wildcard=wildcard)
    return page(search_header({"pattern": pattern, "path": relative}, glob, wildcard), "matches",
                matches, offset, MAX_MATCHES)
