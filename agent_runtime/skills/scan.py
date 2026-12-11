"""One directory listing with its stats, and a path's resolved form: the disk reads the root registry and the
package hash both walk with."""

from __future__ import annotations

import os
from pathlib import Path

__layer__ = "stores"


def listing(directory: str) -> list[os.DirEntry]:
    """One directory's entries, or none when it cannot be listed."""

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
        return path.expanduser().resolve()
    except (OSError, RuntimeError):
        return path.expanduser().absolute()


__all__ = ["entry_stat", "listing", "resolved_path"]
