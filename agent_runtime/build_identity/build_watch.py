"""Hear when the installed build moves: a look at the checkout's ``HEAD`` and the ref it names.

Row ``RT-PKG-ETERNIA-HEARS-WHEN-THE-INSTALLED-HERMES-BUILD-CHANGES`` (H11). ``runtime.build.status`` answers the
fact (:func:`~agent_runtime.build_identity.build_status.running_build_status`); this only says WHEN to re-read
it. An update, an edition switch or a ``git pull`` made by hand all run in another process and all end by
moving ``HEAD`` or the branch ref it names, so a :class:`BuildWatch` reads those files where the change lands
instead of asking each writer to publish.

A watch is an object its owner holds for as long as it listens and reads on its own poll
(:meth:`BuildWatch.moved`): it keeps no thread and nothing in this module, so every owner hears every move
(row ``RT-PKG-EVERY-BUILD-WATCHER-HEARS-THE-INSTALLED-BUILD-MOVE``). Watched by signature (``mtime_ns``, size)
of ``HEAD``, the ref file it names and ``packed-refs``; the ref is re-resolved when ``HEAD`` itself moves (a
branch switch). A wheel or baked install has no checkout and is not watched.
"""

from __future__ import annotations

from pathlib import Path

from .checkout_probe import git_answer
from .process_stamp import SOURCE_GIT, build_stamp

__layer__ = "lanes"

__all__ = ["BuildWatch"]


def _watched_files(root: Path) -> tuple[Path, ...]:
    """``HEAD``, the ref file it names (none when detached) and ``packed-refs``, as git places them for *root*
    (a linked worktree keeps ``HEAD`` in its own git dir and refs in the common one)."""

    paths: list[Path] = []
    for name in ("HEAD", "packed-refs"):
        found, _ = git_answer(root, ["rev-parse", "--git-path", name])
        if found:
            paths.append(root / found)
    ref, _ = git_answer(root, ["symbolic-ref", "-q", "HEAD"])
    if ref:
        found, _ = git_answer(root, ["rev-parse", "--git-path", ref])
        if found:
            paths.append(root / found)
    return tuple(paths)


def _head_signature(paths: tuple[Path, ...]) -> tuple:
    """Each path's ``(mtime_ns, size)``, or ``None`` for one that is absent."""

    signature = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            signature.append(None)
            continue
        signature.append((stat.st_mtime_ns, stat.st_size))
    return tuple(signature)


class BuildWatch:
    """One owner's watch on a checkout, from the moment it is made."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._paths = _watched_files(root)
        self._seen = _head_signature(self._paths)

    @classmethod
    def of_running_build(cls) -> BuildWatch | None:
        """A watch on the checkout this process runs from, or ``None`` for a wheel or baked install."""

        stamp = build_stamp()
        if stamp.source != SOURCE_GIT or not stamp.repo_root:
            return None
        return cls(Path(stamp.repo_root))

    def moved(self) -> bool:
        """True once per observed move of the watched files since the last look."""

        if _head_signature(self._paths) == self._seen:
            return False
        # HEAD itself moved (a branch switch): the ref it names may be another file now.
        self._paths = _watched_files(self._root)
        # MUTATION: keep the old signature here and test_each_build_watch_sees_a_moved_head_once reddens.
        self._seen = _head_signature(self._paths)
        return True
