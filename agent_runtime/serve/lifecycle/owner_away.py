"""No session owner in a data root that is about to be emptied, removed or moved, and none that can start there.

A session owner goes on after the app that started it closes, so a serve that is gone proves nothing about it. One that
works, does not answer or is not ours to stop refuses; an idle one leaves as it does for an update. What is held for the
body is what an owner itself needs to start: the ``gateway.lock`` of the root and of each profile, and for the clients
that would start one upstream's update marker.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from agent_runtime.serve.lifecycle import owner_change
from agent_runtime.vocabulary import LockUnavailable

__layer__ = "lanes"
__all__ = ["owners_away", "owners_busy"]

LOCK = "gateway.lock"
#: A client that only looks holds an owner's lock for an instant.
_A_LOOK_ENDS_WITHIN_S = 2.0


def owners_busy(root: Path) -> str | None:
    """Why the session owners of ``root`` and its profiles can not be ended now, or None: there is none, or each is idle
    and leaves when asked. Only reads."""

    return _look(root)[0]


@contextmanager
def owners_away(root: Path) -> Iterator[tuple[Path, ...]]:
    """End the idle session owners of ``root`` and keep any from starting there for the body. Raises
    :class:`LockUnavailable` with the reason before anything is touched when one works, is silent, is not ours or does not
    leave in time. Yields the files that do it: the body leaves them alone, and their remains are the caller's."""

    from gateway.runtime_ownership import OwnershipConflict, ProfileOwnership, reserve_waiting_out_transient_holders
    from hermes_cli.update_lock import MARKER_NAME, UpdateLock, marker_mutex_path

    if (busy := _look(root)[0]) is not None:
        raise LockUnavailable(busy)
    marker, locks = UpdateLock(path=root / MARKER_NAME), ProfileOwnership()
    try:
        if not marker.acquire():
            raise LockUnavailable("update_in_progress")
        # Looked at again: one may have started before the marker was there.
        busy, owners = _look(root)
        for home in owners:
            # MUTATION: go on whatever it answers and test_an_owner_that_does_not_leave_in_time_refuses reddens.
            if busy is None and (left := owner_change.stop_session_owner(home)).state != "gone":
                busy = f"session_{left.reason}" if left.reason else "session_owner_working"
        if busy is not None:
            raise LockUnavailable(busy)
        homes = _homes(root)
        try:
            reserve_waiting_out_transient_holders(locks, homes, wait_s=_A_LOOK_ENDS_WITHIN_S)
        except (OwnershipConflict, OSError) as exc:
            raise LockUnavailable("session_owner_started") from exc
        except ImportError:  # that Python again: no owner is here (looked above), and the marker keeps clients off
            homes = []
        yield (marker.path, marker_mutex_path(marker.path), *(home / LOCK for home in homes))
    finally:
        locks.close()
        marker.release()


def _homes(root: Path) -> list[Path]:
    """The root and its profiles: any of them may have an owner of its own. A linked folder is not the root's,
    nor is what a linked ``profiles`` leads to."""

    folder = root / "profiles"
    try:
        profiles = [] if _linked(folder) else sorted(folder.iterdir())
    except OSError:
        profiles = []
    return [root, *(home for home in profiles if home.is_dir() and not _linked(home) and home.name[:1] != ".")]


def _linked(folder: Path) -> bool:
    return folder.is_symlink() or getattr(folder, "is_junction", lambda: False)()


def _look(root: Path) -> tuple[str | None, list[Path]]:
    """What keeps an owner here, and the home of each one that is here, once."""

    held = [home for home in _homes(root) if (home / LOCK).exists()]
    if not held:
        return None, []
    from agent_runtime.store import owner_work
    from gateway.runtime_ownership import live_runtime_owner, runtime_lock_held_elsewhere

    owners: dict[int, Path] = {}
    try:
        for home in held:
            if not runtime_lock_held_elsewhere(home):
                continue
            pid = live_runtime_owner(home)
            if pid is None:  # starting, stopping, or a holder that does not say who it is
                return "session_owner_silent", []
            # MUTATION: keep one for each home and the profile the root's owner serves reads silent (the real owner's test).
            owners.setdefault(pid, home)
    except ImportError:  # a Python without the dependencies can ask nobody
        return "session_owner_silent", []
    for pid, home in owners.items():
        work = owner_work(home)
        if not work.answered:
            return "session_owner_silent", []
        if work.busy or work.background:
            return "session_owner_working", []
        if "--idle-exit" not in owner_change._process(pid)[0]:
            return "session_owner_not_ours", []
    return None, list(owners.values())
