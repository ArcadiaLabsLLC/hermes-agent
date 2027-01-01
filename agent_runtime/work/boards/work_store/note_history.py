"""Cold commit times for the notes of one Work board, using Git's path history simplification.

Walk children before parents at a fixed tip. A path takes the first parent identical for that
path (TREESAME). If every parent differs, this commit is the path's most recent change.
Git compares each parent separately in a single diff-tree process per page. Looking only at
first-parent diffs, or picking the newest diff from any branch, gives the wrong time at merges.
"""

from __future__ import annotations

import os
from collections import defaultdict

__layer__ = "stores"

# Bound the diff output and stop once the oldest requested note has an answer.
_HISTORY_PAGE = 1024


def _parent_diffs(git, commits, directory):
    """Map (commit, parent) to NUL-delimited, repo-relative names. A root compares to the empty tree."""

    edges = [(commit, parent) for _, commit, *parents in commits for parent in parents or [b""]]
    # diff-tree --stdin accepts a commit and replacement parents. One explicit parent per line
    # makes even an octopus merge an ordered series of ordinary, independent tree comparisons.
    request = b"".join((commit + b" " + parent).rstrip() + b"\n" for commit, parent in edges)
    done = git(["diff-tree", "--stdin", "--root", "--always", "-r", "--no-renames", "--name-only",
                "-z", "--pretty=tformat:%x00%H %P", "--", directory], input=request)
    if done.returncode or not done.stdout.startswith(b"\0"):
        return None
    # Every header starts with NUL. Git terminates each name (or a header with no changes)
    # with NUL too. An empty filename is impossible, so the record delimiter is unambiguous.
    records = done.stdout[1:].removesuffix(b"\0").split(b"\0\0")
    if len(records) != len(edges):
        return None
    changed = {}
    for edge, record in zip(edges, records):
        header, _, names = record.partition(b"\0")
        if header != b" ".join(edge):
            return None
        changed[edge] = set(names.removeprefix(b"\n").split(b"\0")) if names else set()
    return changed


def _with_ancestors(paths: set[bytes]) -> set[bytes]:
    """A diff's changed paths plus every folder above them (a note may once have been a folder, and a change inside
    counts in a path log); ``.`` when anything changed."""

    changed = {b"."} if paths else set()
    for path in paths:
        while path and path not in changed:
            changed.add(path)
            path = path.rpartition(b"/")[0]
    return changed


def _paths_this_commit_touched(paths: set[bytes], commit: bytes, parents: list[bytes], changes, waiting) -> set[bytes]:
    """Of the notes still looking for their time at ``commit``, the ones it changed against every parent; the rest
    go on waiting at the parent that did not change them."""

    for parent in parents or [b""]:
        touched = paths & _with_ancestors(changes[commit, parent])
        if parent and paths != touched:
            waiting[parent].update(paths - touched)
        paths = touched
        if not paths:
            break
    return paths


def _lone_outlier_time(git, waiting) -> tuple[str, int | None] | None | bool:
    """When one note alone is still waiting, its time from native Git's own path walk from the parent already chosen
    (``(note, time)``); ``False`` when more than one is waiting; ``None`` on a read failure."""

    if len(waiting) != 1:
        return False
    frontier, remaining = next(iter(waiting.items()))
    if len(remaining) != 1:
        return False
    note = os.fsdecode(next(iter(remaining)))
    tail = git(["log", "-1", "--format=%ct", frontier.decode("ascii"), "--", note])
    if tail.returncode:
        return None
    stamp = tail.stdout.strip()
    return note, int(stamp) if stamp.isdigit() else None


def _walk(git, waiting, directory: str, tip: str, until: str | None = None) -> dict[str, int | None] | None:
    """The times of the notes ``waiting`` (commit -> notes) found from ``tip``, over the whole history or down to what
    ``until`` reaches; a note still waiting there is left in ``waiting``. None on a read failure."""

    times: dict[str, int | None] = {}
    offset = 0
    page_size = _HISTORY_PAGE
    while waiting:
        page = git(["rev-list", "--topo-order", "--timestamp", "--parents", f"--max-count={page_size}",
                    f"--skip={offset}", tip, *([f"^{until}"] if until else [])])
        if page.returncode:
            return None
        commits = [line.split() for line in page.stdout.splitlines()]
        if not commits:
            return times if until else None  # over the whole history, a pending parent was absent from it
        changes = _parent_diffs(git, commits, directory)
        if changes is None:
            return None
        for stamp, commit, *parents in commits:
            paths = waiting.pop(commit, set())
            for name in _paths_this_commit_touched(paths, commit, parents, changes, waiting) if paths else ():
                times[os.fsdecode(name)] = int(stamp)
        offset += len(commits)
        page_size = min(8192, 2 * page_size)
        # An old outlier no longer shares work with any other path: native Git skips straight through its history
        # instead of diffing further pages of the whole board. At most one such query per batch.
        outlier = False if until else _lone_outlier_time(git, waiting)
        if outlier is None:
            return None
        if outlier:
            note, time = outlier
            times[note] = time
            break
    return times


def _waiting_at(commit: bytes, notes) -> defaultdict:
    return defaultdict(set, {commit: {os.fsencode(note) for note in notes}})


def batch_note_times(git, tip: str, directory: str, notes: set[str]) -> dict[str, int | None] | None:
    """Return the path-limited times, or None to use the ordinary Git queries on a read failure."""

    found = _walk(git, _waiting_at(tip.encode("ascii"), notes), directory, tip)
    return None if found is None else {**dict.fromkeys(notes), **found}


def advanced_note_times(git, old: str, held: dict[str, int | None], new: str, directory: str,
                        notes: set[str]) -> dict[str, int | None] | None:
    """:func:`batch_note_times` at ``new``, from the times ``held`` at ``old``: the same walk, stopped where it enters
    what ``old`` reaches. A note that gets there at ``old`` itself has the time held. One that gets there at an earlier
    commit (a branch cut before ``old`` and merged since) has it too when the walk from ``old`` passes that commit;
    any other is read from there."""

    waiting = _waiting_at(new.encode("ascii"), notes)
    found = _walk(git, waiting, directory, new, old)
    if found is None:
        return None
    times = {**dict.fromkeys(notes), **found}
    for commit, left in waiting.items():
        passed = _waiting_at(old.encode("ascii"), map(os.fsdecode, left))
        if commit != old.encode("ascii") and _walk(git, passed, directory, old, commit.decode("ascii")) is None:
            return None
        # MUTATION: give every note the time held and test_times_carried_to_a_new_tip_equal_gits reddens.
        same = {os.fsdecode(note) for note in passed.get(commit, ())} & held.keys()
        times.update({note: held[note] for note in same})
        if rest := {os.fsdecode(note) for note in left} - same:
            read = batch_note_times(git, commit.decode("ascii"), directory, rest)
            if read is None:
                return None
            times.update(read)
    return times
