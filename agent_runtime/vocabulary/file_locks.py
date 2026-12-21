"""Exclusive, non-blocking byte-0 file locks on an open handle (program rule 15).

One owner for the platform split (``msvcrt.locking`` on Windows, ``flock``
elsewhere) that ``serve_socket``'s owner lock carried as ``_lock_first_byte`` /
``_unlock_first_byte``. Program §4 names the other copies that fold here in
their own lanes (``mission_chat_turns._lock_fd_*`` folded onto the handle pair
in lane 2B-B).

:func:`hold_file_lock` is the one deadline loop over that pair: a lock file held
across processes, polled until a deadline, refused at once when the holding
thread asks again. It came out of ``locks.py``, which carried its own copy of the
platform split (RT-PKG-THE-SHARED-WORDS-AND-PLUMBING-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR);
the named locks there are only paths handed to it.

``try_lock_fd`` / ``unlock_fd`` are the FILE-DESCRIPTOR pair, moved whole from
``persona_chat_continuity._try_lock/_unlock`` (lane B3): no padding, no errno
translation — they raise the raw ``OSError`` the chat-root lease reads as
"held". A stdlib-only leaf.
"""

from __future__ import annotations

import contextlib
import errno
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from agent_runtime.vocabulary.errors import Refusal

if os.name == "nt":  # pragma: no cover - platform split, both sides exercised in CI
    import msvcrt

    #: What ``msvcrt.locking`` answers when somebody else holds the byte. The raw 13/36 sit beside the named
    #: constants because Windows reports the values without always mapping them onto the errno names.
    _CONTENDED_ERRNOS = frozenset({errno.EACCES, errno.EDEADLK, 13, 36})
else:  # pragma: no cover - platform split
    import fcntl

    #: What ``flock(..., LOCK_NB)`` answers when somebody else holds the file. ``EAGAIN`` and ``EWOULDBLOCK`` are
    #: the same number on Linux and macOS but POSIX does not require it; ``EACCES`` is what some network
    #: filesystems answer instead.
    _CONTENDED_ERRNOS = frozenset({errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK})

__layer__ = "models"

__all__ = [
    "HarnessLockReentered",
    "HarnessLockUnavailable",
    "LockUnavailable",
    "hold_file_lock",
    "try_lock_exclusive",
    "try_lock_fd",
    "unlock",
    "unlock_fd",
]

#: How long :func:`hold_file_lock` sleeps between two non-blocking attempts. One value for both platforms: the
#: deadline is the contract, this is only how finely it is sampled.
_RETRY_SLEEP_SECONDS = 0.05


class LockUnavailable(Exception):
    """Another holder has the lock; a caller may retry. Every other ``OSError`` is not this."""


def try_lock_exclusive(handle) -> None:
    """Exclusive, NON-BLOCKING lock on byte 0, or :class:`LockUnavailable` when another holder has it.

    The file is padded to one byte first because ``msvcrt.locking`` cannot lock
    a region of an empty file; a first opener's lock can refuse that seed write,
    which is contention too. Any errno outside :data:`_CONTENDED_ERRNOS` is a real
    fault and is raised as it came.
    """

    try:
        if os.name == "nt":
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in _CONTENDED_ERRNOS:
            raise LockUnavailable() from exc
        raise


class HarnessLockUnavailable(Refusal, RuntimeError):
    """:func:`hold_file_lock` ran out of time: another holder kept the lock past the deadline."""

    reason = "realm_busy"
    retryable = True


class HarnessLockReentered(HarnessLockUnavailable):
    """The thread asking for the lock already holds it (RT-FILE-LOCK-TAKEN-TWICE-BY-ONE-PROCESS-WAITS-OUT-ITS-TIMEOUT).

    A :class:`HarnessLockUnavailable` so every caller that turns a refusal into a typed answer still does, but
    raised at once: the second take could only wait for its own holder until the deadline (minutes under a
    test's budget, d02e22714e moved one such call out of ``make_realm_local``'s hold)."""


#: The lock paths each thread holds now. Per THREAD, not per process: another thread of this process waiting
#: for a holder is ordinary contention and still waits out its deadline.
_HELD = threading.local()


def _held_by_this_thread() -> set[str]:
    held = getattr(_HELD, "paths", None)
    if held is None:
        held = _HELD.paths = set()
    return held


@contextlib.contextmanager
def hold_file_lock(path: Path, *, timeout_seconds: float) -> Iterator[None]:
    """Hold an exclusive cross-process lock on ``path``, or refuse by deadline.

    ONE retry loop on every platform over :func:`try_lock_exclusive` / :func:`unlock`: contention
    (:class:`LockUnavailable`) is polled at :data:`_RETRY_SLEEP_SECONDS` until ``timeout_seconds`` has passed,
    then refused with :class:`HarnessLockUnavailable` naming the budget; any other ``OSError`` is a real fault
    and is re-raised unwrapped. A zero budget tries once.

    NOT reentrant: a second acquisition from this process opens a fresh handle and contends with the first.
    From ANOTHER thread that is ordinary contention, refused at the deadline. From the thread that holds it,
    it is refused at once (:class:`HarnessLockReentered`, naming the path): it could only wait for itself.
    """

    key = os.path.normcase(os.path.abspath(path))
    held = _held_by_this_thread()
    # MUTATION: drop this refusal and test_a_second_take_by_the_holding_thread_refuses_at_once reddens.
    if key in held:
        raise HarnessLockReentered(f"lock already held by this thread, so taking it again would wait for itself: {path}")
    deadline = time.monotonic() + timeout_seconds
    path.parent.mkdir(parents=True, exist_ok=True)
    # A competing first opener can lock byte zero between our empty-file check and seed write. That write is
    # contention too, under the same deadline. Unbuffered writes cannot leave a refused seed queued for exit.
    with open(path, "a+b", buffering=0) as handle:
        while True:
            try:
                try_lock_exclusive(handle)
                break
            except LockUnavailable as exc:
                if time.monotonic() >= deadline:
                    raise HarnessLockUnavailable(f"lock unavailable after {timeout_seconds:g}s: {path}") from exc
                time.sleep(_RETRY_SLEEP_SECONDS)
        held.add(key)
        try:
            yield
        finally:
            held.discard(key)
            unlock(handle)


def unlock(handle) -> None:
    """Release the byte-0 lock :func:`try_lock_exclusive` took."""

    if os.name == "nt":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def try_lock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)
