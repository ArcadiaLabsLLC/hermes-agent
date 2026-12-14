"""One sweeper per checkout change: the fork's guard around upstream's launch-time bytecode sweep.

Upstream's ``main_web_build._sweep_stale_bytecode_if_checkout_changed`` clears ``__pycache__`` when
the checkout fingerprint moved. Two hermes children booting against one checkout both reached it
12 ms apart on 2026-08-17, each purged ~175 directories and each recompiled what the other had just
deleted (BW-H2). :func:`single_winner_sweep` wraps upstream's sweep so that:

- a commit that moved no runtime file (``agent_runtime.install_roots.build_identity.code_tree_unchanged``) is
  restamped and keeps its bytecode;
- exactly one process sweeps: it claims an ``O_EXCL`` lock, the others wait briefly for it and go on
  WITHOUT sweeping (fail-open: a second purge is the cost being removed); a lock older than
  :data:`LOCK_STALE_SECONDS` is a dead sweeper's and is broken; a checkout that cannot hold a lock
  still sweeps, so the stale-bytecode guard (#6207, #60242) is never lost;
- the outcome is logged as ``outcome=swept`` / ``waited_for_winner`` / ``proceeded_unswept`` with
  ``swept_ms=``, and the duration goes to the boot clock on every path, early returns included.

The fingerprint comparison runs before the lock, so an unchanged checkout never touches it. The lock
lives in a directory that git-ignores itself, so ``git status`` and ``hermes update``'s autostash
never see it. Upstream PR #128840 carries the same lock.
"""

from __future__ import annotations

import enum
import functools
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

from hermes_cli.fork_install.boot_clock import record_bytecode_sweep_ms

logger = logging.getLogger(__name__)

#: How long a loser waits for the winner before going on unswept.
LOCK_WAIT_SECONDS = 20.0
#: A lock this old belongs to a sweeper that died mid-walk. Age is the file's mtime, not a pid:
#: a pid is only checkable on the machine that wrote it, and a checkout can be on a share.
LOCK_STALE_SECONDS = 120.0
LOCK_DIR = ".bytecode-sweep"
LOCK_FILE = "lock"


class _Claim(enum.Enum):
    CLAIMED = "claimed"
    CONTENDED = "contended"
    #: Nobody here can hold a lock (a read-only root, a share without O_EXCL): sweep anyway.
    UNAVAILABLE = "unavailable"


def single_winner_sweep(
    sweep: Callable[[], None],
    recorded_fingerprint: Callable[[Path], str],
    restamp: Callable[[], None],
) -> Callable[[], None]:
    """Upstream's ``sweep`` behind the code-tree skip, the single-winner lock and the boot clock.

    ``recorded_fingerprint(root)`` reads the stamp the last sweep wrote and ``restamp()`` writes the
    current one: upstream's own two helpers, passed in by its one fork line. Never raises.
    """

    @functools.wraps(sweep)
    def guarded() -> None:
        started = time.monotonic()
        try:
            _sweep_once(sweep, recorded_fingerprint, restamp, started)
        except Exception as exc:
            logger.debug("Stale-bytecode launch sweep failed: %s", exc)
        finally:
            record_bytecode_sweep_ms(_elapsed_ms(started))

    return guarded


def _sweep_once(
    sweep: Callable[[], None],
    recorded_fingerprint: Callable[[Path], str],
    restamp: Callable[[], None],
    started: float,
) -> None:
    from agent_runtime.upstream_doors import checkout_revision_fingerprint
    from hermes_cli.main import PROJECT_ROOT

    current = checkout_revision_fingerprint(PROJECT_ROOT)
    if not current:
        return  # non-git install: the ZIP update path clears explicitly
    recorded = recorded_fingerprint(PROJECT_ROOT)
    if recorded == current:
        return
    if _code_tree_unchanged(PROJECT_ROOT, recorded, current):
        restamp()
        logger.info(
            "Checkout changed since last launch (%s -> %s): code tree unchanged, bytecode kept",
            recorded,
            current,
        )
        return
    lock = _lock_path(PROJECT_ROOT)
    claim = _claim_lock(lock)
    if claim is _Claim.CONTENDED:
        outcome = "waited_for_winner" if _await_winner(lock) else "proceeded_unswept"
        _log_outcome(outcome, recorded, current, started)
        return
    try:
        sweep()
        _log_outcome("swept", recorded, current, started)
    finally:
        # Released after upstream's restamp, so a waking loser re-reads a matching fingerprint.
        # An UNAVAILABLE claim holds nothing and must not unlink a concurrent winner's lock.
        if claim is _Claim.CLAIMED:
            _release(lock)


def _code_tree_unchanged(root: Path, recorded: str, current: str) -> bool:
    """Whether the two ``git:<ref>:<sha>`` fingerprints name commits with one code tree.

    ``agent_runtime.install_roots.build_identity`` is imported here, on the changed-checkout path only: the
    runtime package costs ~50 ms that an unchanged boot never pays. Any unanswerable side is False.
    """

    from agent_runtime.install_roots import code_tree_unchanged

    def sha(fingerprint: str) -> str:
        return fingerprint.rsplit(":", 1)[-1] if fingerprint.startswith("git:") else ""

    try:
        return code_tree_unchanged(root, sha(recorded), sha(current))
    except Exception as exc:
        logger.debug("code-tree comparison skipped: %s", exc)
        return False


def _lock_path(root: Path) -> Path:
    directory = root / LOCK_DIR
    try:
        directory.mkdir(parents=True, exist_ok=True)
        ignore = directory / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8", newline="\n")
    except OSError:
        pass  # the claim then answers UNAVAILABLE
    return directory / LOCK_FILE


def _claim_lock(lock: Path) -> _Claim:
    """``O_EXCL``, so a loser defers to the winner instead of overwriting its claim."""

    for attempt in range(2):
        try:
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            # The second attempt follows a broken stale lock; losing it means a third process
            # claimed in the gap, which is still contended.
            if attempt or not _break_if_stale(lock):
                return _Claim.CONTENDED
            continue
        except OSError:
            return _Claim.UNAVAILABLE
        try:
            os.write(fd, f"{os.getpid()}\n".encode())
        except OSError:
            pass
        finally:
            os.close(fd)
        return _Claim.CLAIMED
    return _Claim.CONTENDED


def _break_if_stale(lock: Path) -> bool:
    try:
        age = time.time() - lock.stat().st_mtime
        if age < LOCK_STALE_SECONDS:
            return False
        lock.unlink()
    except OSError:
        return False  # gone already, or the filesystem refused: not this process's to care
    logger.debug("Broke a stale bytecode-sweep lock (%.0fs old): %s", age, lock)
    return True


def _await_winner(lock: Path) -> bool:
    """True when the winner released in time; False when the wait expired or the lock went stale."""

    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while time.monotonic() < deadline:
        if not lock.exists():
            return True
        if _break_if_stale(lock):
            return False
        time.sleep(0.05)
    return not lock.exists()


def _release(lock: Path) -> None:
    # Imported here for the same ~50 ms reason as build_identity: only the winner gets here.
    from agent_runtime.install_roots import unlink_quietly

    unlink_quietly(lock)


def _log_outcome(outcome: str, recorded: str, current: str, started: float) -> None:
    logger.info(
        "Stale __pycache__ sweep for checkout change (%s -> %s): outcome=%s swept_ms=%d",
        recorded or "unknown",
        current,
        outcome,
        _elapsed_ms(started),
    )


def _elapsed_ms(started: float) -> int:
    return int(max(0.0, time.monotonic() - started) * 1000)
