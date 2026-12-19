"""Hear when the installed build moves: one watcher on the checkout's ``HEAD`` and the ref it names.

Row ``RT-PKG-ETERNIA-HEARS-WHEN-THE-INSTALLED-HERMES-BUILD-CHANGES`` (H11). ``runtime.build.status`` answers the
fact (:func:`~agent_runtime.install_roots.build_status.running_build_status`); this only says WHEN to re-read
it. An update, an edition switch or a ``git pull`` made by hand all run in another process and all end by
moving ``HEAD`` or the branch ref it names, so the watcher reads those files where the change lands instead of
asking each writer to publish. It runs only while someone listens: :func:`watch_build` starts it once (the
first ``runtime.lists.subscribe``) and it ends when ``wanted()`` says no one does.

Watched by signature (``mtime_ns``, size) of ``HEAD``, the ref file it names and ``packed-refs``, read every
:data:`BUILD_WATCH_SECONDS`; the ref is re-resolved when ``HEAD`` itself moves (a branch switch). A wheel or
baked install has no checkout and is not watched.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

from .checkout_probe import git_answer
from .process_stamp import SOURCE_GIT, build_stamp

__layer__ = "lanes"

__all__ = ["BUILD_WATCH_SECONDS", "build_signature", "watch_build", "watched_build_files"]

logger = logging.getLogger(__name__)

#: How often the watcher reads the watched files' signatures while anyone listens.
BUILD_WATCH_SECONDS = 2.0

_LOCK = threading.Lock()
_watcher: threading.Thread | None = None


def watched_build_files(root: Path) -> tuple[Path, ...]:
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


def build_signature(paths: tuple[Path, ...]) -> tuple:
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


def _watched_checkout() -> Path | None:
    stamp = build_stamp()
    if stamp.source != SOURCE_GIT or not stamp.repo_root:
        return None
    return Path(stamp.repo_root)


def watch_build(on_change: Callable[[], None], wanted: Callable[[], bool], *,
                root: Path | None = None, interval: float | None = None) -> bool:
    """Start the one watcher unless it runs; True when this call started it. *on_change* runs once per
    observed move of the watched files; the watcher ends at the first read where ``wanted()`` is false."""

    global _watcher
    root = root if root is not None else _watched_checkout()
    if root is None:
        return False
    with _LOCK:
        if _watcher is not None:
            return False
        _watcher = threading.Thread(target=_watch_loop, args=(root, on_change, wanted, interval),
                                    name="build-watch", daemon=True)
        _watcher.start()
    return True


def _watch_loop(root: Path, on_change: Callable[[], None], wanted: Callable[[], bool], interval: float | None) -> None:
    global _watcher
    stop = threading.Event()
    paths = watched_build_files(root)
    seen = build_signature(paths)
    while True:
        stop.wait(BUILD_WATCH_SECONDS if interval is None else interval)
        with _LOCK:
            if not wanted():
                _watcher = None
                return
        now = build_signature(paths)
        if now == seen:
            continue
        # HEAD itself moved (a branch switch): the ref it names may be another file now.
        paths = watched_build_files(root)
        seen = build_signature(paths)
        try:
            # MUTATION: skip this call and test_a_moved_head_tells_each_listener_once reddens.
            on_change()
        except Exception:  # health: allow BLE001 -- a failed notice must not end the watch
            logger.warning("build change notice failed", exc_info=True)
