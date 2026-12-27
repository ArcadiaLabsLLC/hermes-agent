"""Queue notes at the board root or in one visible domain, the layout shared with Eternia."""

from __future__ import annotations

import os
from pathlib import Path, PurePath, PurePosixPath
from stat import FILE_ATTRIBUTE_REPARSE_POINT
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.work.boards.work_store.grammar import Row

__layer__ = "policy"


def is_note_name(relative: str) -> bool:
    """A POSIX note name relative to the live or archive queue directory."""
    parts = relative.split("/")
    return (len(parts) <= 2 and all(part and not part.startswith(".") for part in parts)
            and relative.lower().endswith(".md"))


def queue_dir_of(note: PurePath) -> PurePath:
    """The conventional live queue directory, or the file's directory for a standalone queue."""
    return next((parent for parent in note.parents if parent.name == "20 — Active Initiatives"), note.parent)


def note_label(note: str) -> str:
    """The queue-relative name in an operator message, also for a close step's absolute file path."""
    path = PurePosixPath(note.replace("\\", "/"))
    return path.as_posix() if is_note_name(path.as_posix()) else path.relative_to(queue_dir_of(path)).as_posix()


def _linked(path: Path) -> bool:
    if os.name == "nt":
        return bool(path.lstat().st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT)
    return path.is_symlink()


def is_note_file(directory: Path, path: Path) -> bool:
    """Check a named existing file by the same depth, visibility and link rules as discovery."""
    if not path.is_relative_to(directory):
        return False
    relative = path.relative_to(directory)
    return (is_note_name(relative.as_posix()) and path.is_file() and not _linked(directory)
            and path.resolve() == directory.resolve() / relative)


def note_paths(directory: Path) -> list[Path]:
    """Sorted regular notes, descending at most once and never through a linked domain or note."""
    if not directory.is_dir() or _linked(directory):
        return []
    found = []
    for entry in directory.iterdir():
        if entry.name.startswith(".") or _linked(entry):
            continue
        if entry.is_dir():
            found.extend(child for child in entry.iterdir() if is_note_name(child.name)
                         and not _linked(child) and child.is_file())
        elif entry.is_file() and is_note_name(entry.name):
            found.append(entry)
    return sorted(found, key=lambda path: path.relative_to(directory).as_posix())


def brief_text(row: "Row", worktree: Path | None) -> str:
    """The text of the brief note the row's `brief:` pointer names, read from `worktree` ("" when none)."""

    segment = next((s for s in row.segments[1:] if s.startswith("brief:")), None)
    pointer = next((p for p in row.pointers if segment and f"`{p}`" in segment), None)
    path = (worktree / pointer).resolve() if worktree and pointer else None
    # A task's text is the team's: it names a note of the board's own checkout, never another file of this computer.
    # MUTATION: drop the containment and test_a_brief_is_a_note_of_the_boards_checkout reddens.
    inside = path is not None and path.is_relative_to(worktree.resolve()) and ".git" not in path.relative_to(worktree.resolve()).parts
    return path.read_bytes().decode("utf-8") if inside and path.is_file() else ""
