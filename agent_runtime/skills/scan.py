"""One directory listing with its stats, a path's resolved form, and the skill packages directly under a root:
the disk reads the root registry, the package hash and the package listings walk with."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

from agent_runtime.vocabulary import read_once, real_path

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.


def listing(directory: str) -> list[os.DirEntry]:
    """One directory's entries, or none when it cannot be listed. Inside one reading each folder is listed once, and an
    entry keeps what it was asked: the root's look and the package's hash share it."""

    # MUTATION: list it each time and test_a_list_looks_a_few_times_at_the_disk passes its room.
    return read_once(("folder", directory), lambda: _listed(directory))


def _listed(directory: str) -> list[os.DirEntry]:
    try:
        with os.scandir(directory) as entries:
            return list(entries)
    except OSError:
        return []


def entry_stat(entry: os.DirEntry) -> tuple[int | None, int | None]:
    """(mtime_ns, size) from the listing (free on Windows), or (None, None)."""

    try:
        stat = entry.stat()
    except OSError:
        return None, None
    return stat.st_mtime_ns, stat.st_size


def resolved_path(path: Path) -> Path:
    """``path`` resolved, or made absolute when it cannot be resolved."""

    try:
        return Path(real_path(path.expanduser()))
    except (OSError, RuntimeError):
        return path.expanduser().absolute()


def _has_skill_md(package_dir: Path) -> bool:
    return package_dir.is_dir() and (package_dir / "SKILL.md").is_file()


def iter_skill_packages(root: Path) -> Iterator[tuple[str, Path]]:
    """``(slug, package_dir)`` for each skill package directly under ``root``, by name.

    A top-level folder holding ``SKILL.md`` is a bare package (slug = its name); one without is a category, and
    each child folder holding ``SKILL.md`` is ``<category>/<name>`` (one level only). Dot-prefixed and excluded
    folders are skipped, and a category's skill support folders too.
    """
    from agent.skill_utils import EXCLUDED_SKILL_DIRS, SKILL_SUPPORT_DIRS

    def skipped(name: str) -> bool:
        return name.startswith(".") or name in EXCLUDED_SKILL_DIRS

    if not root.is_dir():
        return
    for top in sorted(root.iterdir(), key=lambda p: p.name):
        if not top.is_dir() or skipped(top.name):
            continue
        if _has_skill_md(top):
            yield top.name, top
            continue
        for child in sorted(top.iterdir(), key=lambda p: p.name):
            if child.is_dir() and not skipped(child.name) and child.name not in SKILL_SUPPORT_DIRS and _has_skill_md(child):
                yield f"{top.name}/{child.name}", child


__all__ = ["entry_stat", "iter_skill_packages", "listing", "resolved_path"]
