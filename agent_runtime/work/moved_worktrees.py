"""The git worktrees inside a namespace that moved: a worktree and its clone name each other by absolute path.

One step of ``hermes namespace move`` (``worktrees_follow``), in the copy alone. Not ``git worktree repair``: while the old
folder is kept, git (2.43) follows a copied worktree's link there and writes the new place into the OLD clone. A pair of
which one half lies outside the folder is the person's and stays; the board's writer cuts its own worktree again.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from agent_runtime.install_roots import STORE_DIRNAME
from agent_runtime.work.locations import COURSES_DIRNAME, WORK_DIRNAME

__layer__ = "stores"
__all__ = ["worktrees_follow"]

#: Where Hermes keeps clones: a workspace's brain, an agent's course, and the slots it cloned or made
#: (``workspace_slot_clone_home``).
_CLONES = (f"{STORE_DIRNAME}/{WORK_DIRNAME}/*/*", f"{STORE_DIRNAME}/{COURSES_DIRNAME}/*/*", "repos/*/*")
_LINK = "gitdir: "


def worktrees_follow(root: Path, now: Callable[[str], str]) -> None:
    """Every worktree in the copy belongs to the clone in the copy, and that clone knows where it is."""

    for clones in _CLONES:
        for back in sorted(root.glob(f"{clones}/.git/worktrees/*/gitdir")):
            tree_link = _moved(back.read_text(encoding="utf-8").strip(), now)
            link = Path(tree_link) if tree_link else None
            # A clone behind a link is the person's own, whatever it holds.
            if link is None or not link.is_file() or not back.resolve().is_relative_to(root.resolve()):
                continue
            admin = _moved(link.read_text(encoding="utf-8").strip().removeprefix(_LINK), now)
            # MUTATION: write neither and test_a_worktree_stays_with_its_clone is red.
            if admin is not None:
                _write(back, tree_link)
                _write(link, _LINK + admin)


def _moved(recorded: str, now: Callable[[str], str]) -> str | None:
    return None if (place := now(recorded)) == recorded else Path(place).as_posix()


def _write(path: Path, text: str) -> None:
    """In place: git hides its files on Windows, and a hidden file can not be made anew over itself."""

    with path.open("r+", encoding="utf-8", newline="") as handle:
        handle.write(text + "\n")
        handle.truncate()
