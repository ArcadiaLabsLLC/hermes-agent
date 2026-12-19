"""The phone git's working-tree helpers: a hard reset, git's spelling of a status listing, and the path filter every step shares."""

from __future__ import annotations

import os
import stat
from collections.abc import Sequence
from typing import Any

from dulwich import porcelain
from dulwich.repo import Repo

from agent_runtime.realms.sync.realm_sync.git_dulwich_words import b, identity, s

__layer__ = "stores"
__all__ = ["a_link_git_wrote_as_it_is", "fold_untracked_folders", "reset_worktree", "status_path", "within_paths"]

def reset_worktree(repo: Repo, sha: bytes) -> None:
    """Dulwich resolves a reflog committer even on the first checkout of an empty device."""
    name, email = identity()
    porcelain.reset(repo, "hard", sha, env={"GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email})


def fold_untracked_folders(untracked: set[str], index: Any) -> set[str]:
    """git's normal untracked mode over an "all" listing: a file under a folder that holds no tracked file is
    listed as that folder, the outermost such one, once (``loose/a/b.txt`` -> ``loose/``)."""

    tracked_folders: set[str] = set()
    for key in index:
        parts = s(key).split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            tracked_folders.add("/".join(parts[:depth]))
    folded: set[str] = set()
    for path in untracked:
        parts = path.split("/")
        for depth in range(1, len(parts)):
            folder = "/".join(parts[:depth])
            if folder not in tracked_folders:
                folded.add(folder + "/")
                break
        else:
            folded.add(path)
    return folded


def status_path(raw: bytes | str) -> str:
    r"""A path ``porcelain.status`` listed, in git's ``/`` spelling.

    dulwich answers status in the file system's spelling, so on Windows every changed path came back as
    ``realms\<id>\store\…``, :func:`within_paths` matched none of them against the ``realms/<id>`` a publish
    asks about, and a publish committed nothing (hermes row
    RT-FU-FOUR-MORE-AGENT-RUNTIME-TESTS-RED-ON-MAIN-ON-WINDOWS: the eleven ``[dulwich]`` cases of ``tests/agent_runtime/test_realm_sync_publish_keeps_team_copies.py``, the
    member's own card edit never reaching the team). A ``\`` is never a file-name character there, so only Windows
    folds it.

    MUTATION: return ``s(raw)`` and test_a_publish_carries_the_members_own_edit[dulwich] reddens on Windows.
    """

    path = s(raw) if isinstance(raw, bytes) else raw
    return path.replace(os.sep, "/") if os.sep != "/" else path


def a_link_git_wrote_as_it_is(repo: Repo, index: Any, path: str) -> bool:
    r"""Whether ``path``, listed unstaged, is a tracked symlink whose target differs from its blob only by ``\``.

    git for Windows checks a symlink out with the OS's separator (the blob ``../r`` becomes the link ``..\r``) and
    git's own status calls it clean; dulwich compares the raw link text with the blob, so on Windows every tracked
    symlink read as an edit and ``changed()`` / ``state().dirty`` never came back clean (hermes row
    RT-FU-SEVEN-MORE-AGENT-RUNTIME-TEST-FILES-RED-ON-MAIN-ON-WINDOWS). Only the separator is folded: a link
    retargeted anywhere else is still an edit.

    MUTATION: answer ``False`` and test_a_tracked_symlink_to_a_folder_is_no_new_folder[dulwich] reddens on Windows.
    """

    try:
        entry = index[b(path)]
    except KeyError:
        return False
    mode = getattr(entry, "mode", None)  # a conflicted entry has none
    if mode is None or not stat.S_ISLNK(mode):
        return False
    full = os.path.join(repo.path, *path.split("/"))
    try:
        target = os.readlink(full)
    except OSError:
        return False
    return target.replace(os.sep, "/") == s(repo[entry.sha].data)


def within_paths(path: str, prefixes: Sequence[str]) -> bool:
    if not prefixes:
        return True
    for prefix in prefixes:
        prefix = prefix.rstrip("/")
        if prefix in ("", ".") or path == prefix or path.startswith(prefix + "/"):
            return True
    return False
