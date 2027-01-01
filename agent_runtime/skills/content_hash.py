"""The content hash of a skill package (install receipts and the resolver compare its bytes; a realm version
restore compares its content, line endings aside), and the files it covers."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from agent_runtime.skills.scan import entry_stat, listing
from agent_runtime.vocabulary import canonicalize_text_bytes, read_once, register_process_state

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.

#: (package base, every hashed file's (relative, mtime_ns, size)) -> digest. One per process on purpose: the
#: key is the package's files and their stamps, so the same bytes hash once whichever profile asks, and any
#: edit misses. Cleared whole when it reaches ``_CONTENT_HASH_CACHE_MAX``.
_CONTENT_HASH_CACHE: dict[tuple[object, ...], str] = {}

_CONTENT_HASH_CACHE_MAX = 4096


def clear_content_hash_cache() -> None:
    """Drop every memoized package hash; the next ask re-reads the package."""
    _CONTENT_HASH_CACHE.clear()


register_process_state(__name__, clear_content_hash_cache, holds=("_CONTENT_HASH_CACHE",))


def _package_file_stamps(
    skill_dir: Path,
) -> list[tuple[str, Path, int | None, int | None]]:
    """The package's hashed files as (relative, path, mtime_ns, size), in hash order.

    h-chatperf: the same file SET and the same ORDER as the
    ``sorted(skill_dir.rglob("*"))`` + ``is_file()`` + per-path ``stat()`` this
    replaced -- the digest depends on both, and install receipts compare it --
    but one ``os.scandir`` walk, whose stats come with the listing on Windows.
    ~2.2 ms a package warm before, paid per accessible skill on every chat turn's
    observability row.

    Equivalences, each deliberate: a directory is descended only when it is a
    real directory (``rglob`` does not follow directory symlinks); a file is
    kept when ``is_file()`` holds through a symlink (as ``Path.is_file`` does);
    a name starting with ``.`` or in ``EXCLUDED_SKILL_DIRS`` drops everything
    beneath it (the old filter rejected any path with such a PART); and the
    final order is ``sorted()`` over the same ``Path`` objects.
    """
    from agent import skill_utils as _skills

    excluded = _skills.EXCLUDED_SKILL_DIRS
    found: list[tuple[Path, tuple[str, ...], int | None, int | None]] = []
    stack: list[tuple[str, tuple[str, ...]]] = [(str(skill_dir), ())]
    while stack:
        directory, prefix = stack.pop()
        for entry in listing(directory):
            if entry.name.startswith(".") or entry.name in excluded:
                continue
            parts = (*prefix, entry.name)
            kind = _package_entry_kind(entry)
            if kind == "dir":
                stack.append((entry.path, parts))
            elif kind == "file":
                found.append((Path(entry.path), parts, *entry_stat(entry)))
    found.sort(key=lambda item: item[0])
    return [("/".join(parts), path, mtime, size) for path, parts, mtime, size in found]


def _package_entry_kind(entry: os.DirEntry) -> str:
    """``dir`` (a real directory, never a symlinked one -- ``rglob`` does not
    follow them), ``file`` (``is_file`` through a symlink), else ``skip``."""

    try:
        if entry.is_dir(follow_symlinks=False):
            return "dir"
        return "file" if entry.is_file() else "skip"
    except OSError:
        return "skip"


def package_files(skill_dir: Path) -> list[Path]:
    """The files a skill package publishes and hashes, in hash order (dotfiles and ``EXCLUDED_SKILL_DIRS`` dropped)."""
    return [source for _relative, source, _mtime, _size in _package_file_stamps(skill_dir)]


def _flat_file_stamps(skill_md: Path) -> list[tuple[str, Path, int | None, int | None]]:
    """A legacy flat skill is its one file."""
    try:
        st = skill_md.stat()
        return [(skill_md.name, skill_md, st.st_mtime_ns, st.st_size)]
    except OSError:
        return [(skill_md.name, skill_md, None, None)]


def skill_package_content_hash(skill_dir: Path | None, skill_md: Path) -> str:
    """Stable content hash for the exact skill package the resolver selected.

    mtime-cached (see ``_CONTENT_HASH_CACHE``): the returned digest is identical
    to an uncached run; repeats within a build skip re-reading unchanged files.
    """
    return read_once(("skill package", skill_dir, skill_md), lambda: _content_hash(skill_dir, skill_md))


def _content_hash(skill_dir: Path | None, skill_md: Path) -> str:
    base = skill_md.parent if skill_dir is None else skill_dir
    stamped = _flat_file_stamps(skill_md) if skill_dir is None else _package_file_stamps(skill_dir)
    cache_key = (str(base), tuple((relative, mtime, size) for relative, _source, mtime, size in stamped))
    cached = _CONTENT_HASH_CACHE.get(cache_key)
    if cached is not None:
        return cached

    digest = hashlib.sha256()
    for relative, source, _mtime, _size in stamped:
        digest.update(relative.encode("utf-8", errors="replace"))
        digest.update(b"\x00")
        try:
            digest.update(source.read_bytes())
        except OSError:
            digest.update(b"<unreadable>")
        digest.update(b"\x00")
    value = digest.hexdigest()
    if len(_CONTENT_HASH_CACHE) >= _CONTENT_HASH_CACHE_MAX:
        _CONTENT_HASH_CACHE.clear()
    _CONTENT_HASH_CACHE[cache_key] = value
    return value


def skill_package_sync_hash(package_dir: Path) -> str:
    """EOL-agnostic content hash of a skill package: the same files, order and digest shape as
    :func:`skill_package_content_hash`, each file's bytes canonicalized to LF first
    (:func:`agent_runtime.vocabulary.canonicalize_text_bytes`), so a CRLF working copy and an LF published copy of
    one package hash equal. The byte hash answers "are these the same bytes on disk"; this one answers "is this
    the same content", the question a realm version restore asks of the realm's skills folder against a version's.

    Not memoized: the byte hash's cache is keyed on the same files' stamps, and a second namespace over that key
    space is how two caches come to disagree.
    """
    digest = hashlib.sha256()
    for relative, source, _mtime, _size in _package_file_stamps(Path(package_dir)):
        digest.update(relative.encode("utf-8", errors="replace"))
        digest.update(b"\x00")
        try:
            digest.update(canonicalize_text_bytes(source.read_bytes()))
        except OSError:
            digest.update(b"<unreadable>")
        digest.update(b"\x00")
    return digest.hexdigest()


__all__ = ["clear_content_hash_cache", "package_files", "skill_package_content_hash", "skill_package_sync_hash"]
