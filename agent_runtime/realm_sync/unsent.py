"""The commits of a realm's clone that its repository never got.

A publish whose push was refused or never arrived leaves its commit, made by whatever version of hermes was here then,
and the next push carries it as it is, with every file it ever held. So a publish asks those commits against the
remote's tip first: when one holds a key they are taken back, and what the files are now is checked and committed anew
(:func:`joined_unsent`). After it, ``HEAD`` differs from the remote only by commits that hold no key.
"""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from agent_runtime.realm_git import LookedFiles, sync_git
from agent_runtime.realm_kit import RealmSyncError, file_key_line

__layer__ = "stores"
__all__ = ["joined_unsent"]

#: Every realm's folder is under it; a personal repository may hold several, and one push sends them all.
_REALMS = "realms"


def _tip(git) -> str | None:
    upstream = git.upstream()
    return git.resolve(upstream) if upstream else None


@contextmanager
def joined_unsent(repo: Path) -> Iterator[int]:
    """Within it, commits the repository never got and that hold a key are no commits any more: their files are as they
    were, changed and not committed, so the publish checks and commits them anew. Answers how many. When the publish
    is refused the commits are back; one that stops half way leaves the files, which the next publish sends."""

    git = sync_git(repo)
    before = git.resolve("HEAD")
    unsent = git.unsent() if before else ()
    tip = _tip(git)
    if not unsent or not _hold_a_key(git, unsent, tip):
        yield 0
        return
    if tip is None and git.has_remote_refs():
        raise RealmSyncError("sync_not_adopted", "This computer's copy follows no branch of the realm's repository; "
                             "pull before publishing.", retryable=True, safe_details={})
    git.uncommit(tip)
    try:
        yield len(unsent)
    except BaseException:
        # MUTATION: drop this and test_a_key_in_a_commit_that_never_arrived_stays_here reddens.
        if git.resolve("HEAD") == tip:
            git.uncommit(before)
        raise


def _hold_a_key(git, commits: tuple[str, ...], tip: str | None) -> bool:
    asked: set[tuple[str, bytes]] = set()
    for commit in commits:
        paths = git.changed_between(tip, commit, _REALMS) if tip else git.tree_paths(commit)
        with tempfile.TemporaryDirectory(prefix="realm-unsent-") as tmp:
            if not paths or git.read_tree_at(commit, _REALMS, Path(tmp)) is None:
                continue
            for path in paths:
                file = Path(tmp, "tree", *path.split("/"))
                if not path.startswith(f"{_REALMS}/") or file.is_symlink() or not file.is_file():
                    continue
                seen = (path, hashlib.sha256(file.read_bytes()).digest())
                if seen not in asked and file_key_line(file) is not None and not _looked_at(path, file):
                    return True
                asked.add(seen)
    return False


def _looked_at(path: str, file: Path) -> bool:
    """Whether the person said this file, as the commit holds it, has no key. ``path`` is ``realms/<realm>/…``."""
    return LookedFiles(path.split("/")[1]).lets(file.read_bytes(), leaving=True)
