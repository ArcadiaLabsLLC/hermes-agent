"""One sweeper per checkout change, read through the consumer: ``hermes_cli.main``'s launch sweep.

The witness is a COUNT of purge calls (a fake owned here), the logged ``outcome=`` and the lock and
stamp files, never a duration. Each case names the mutation it was watched red under.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

from hermes_cli import main as hermes_main
from hermes_cli import main_web_build
from hermes_cli.fork_install import boot_clock
from hermes_cli.fork_install import bytecode_sweep

OLD, NEW = "0" * 40, "b" * 40


class _CountingPurge:
    """Stands in for upstream's ``_clear_bytecode_cache``; can hold the winner inside the purge."""

    def __init__(self, *, hold: bool = False) -> None:
        self.calls = 0
        self.hold = hold
        self.entered = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()

    def __call__(self, root: Path) -> int:
        with self._lock:
            self.calls += 1
        self.entered.set()
        if self.hold:
            self.release.wait(timeout=8)
        return 4


@pytest.fixture
def repo(monkeypatch, tmp_path) -> Path:
    root = tmp_path / "repo"
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (root / ".git" / "refs" / "heads" / "main").write_text(NEW + "\n", encoding="utf-8")
    _stamp(root, OLD)
    monkeypatch.setattr(hermes_main, "PROJECT_ROOT", root)
    monkeypatch.setattr(bytecode_sweep, "LOCK_WAIT_SECONDS", 0.2)
    boot_clock.reset_for_tests()
    boot_clock.mark_main_entered()  # the sweep is timed into the boot main() opens
    yield root
    boot_clock.reset_for_tests()


@pytest.fixture
def purge(monkeypatch) -> _CountingPurge:
    fake = _CountingPurge()
    monkeypatch.setattr(hermes_main, "_clear_bytecode_cache", fake)
    return fake


def _stamp(root: Path, sha: str) -> None:
    (root / main_web_build._BYTECODE_FINGERPRINT_FILE).write_text(f"git:refs/heads/main:{sha}", encoding="utf-8")


def _stamped(root: Path) -> str:
    return (root / main_web_build._BYTECODE_FINGERPRINT_FILE).read_text(encoding="utf-8").rsplit(":", 1)[-1]


def _lock(root: Path) -> Path:
    return root / bytecode_sweep.LOCK_DIR / bytecode_sweep.LOCK_FILE


def _held_lock(root: Path, *, age: float = 0.0) -> Path:
    lock = _lock(root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_bytes(b"424242\n")
    then = time.time() - age
    os.utime(lock, (then, then))
    return lock


def _outcomes(caplog) -> list[str]:
    return [
        token.split("=", 1)[1]
        for record in caplog.records
        for token in record.getMessage().split()
        if token.startswith("outcome=")
    ]


def _sweep(caplog) -> None:
    with caplog.at_level(logging.INFO, logger=bytecode_sweep.logger.name):
        hermes_main._sweep_stale_bytecode_if_checkout_changed()


def test_the_winner_sweeps_restamps_releases_and_times_itself(repo, purge, caplog):
    """Mutation: drop ``record_bytecode_sweep_ms`` from the wrapper's ``finally`` -> the boot clock
    stays None. Mutation: release only on CONTENDED -> the lock is left behind."""
    _sweep(caplog)
    assert purge.calls == 1
    assert _outcomes(caplog) == ["swept"]
    assert _stamped(repo) == NEW
    assert not _lock(repo).exists()
    assert boot_clock.boot_marks()["BYTECODE_SWEEP_MS"] is not None


def test_an_unchanged_checkout_never_touches_the_lock_and_is_still_timed(repo, purge, caplog):
    """Mutation: claim the lock before comparing fingerprints -> the lock directory appears."""
    _stamp(repo, NEW)
    _sweep(caplog)
    assert purge.calls == 0
    assert not (repo / bytecode_sweep.LOCK_DIR).exists()
    assert boot_clock.boot_marks()["BYTECODE_SWEEP_MS"] is not None


def test_two_concurrent_entries_run_exactly_one_sweep(repo, monkeypatch, caplog):
    """Mutation: treat CONTENDED as CLAIMED (everybody wins) -> ``purge.calls == 2``.

    The winner is held inside the purge until both threads are past the fingerprint check."""
    held = _CountingPurge(hold=True)
    monkeypatch.setattr(hermes_main, "_clear_bytecode_cache", held)
    monkeypatch.setattr(bytecode_sweep, "LOCK_WAIT_SECONDS", 5.0)
    with caplog.at_level(logging.INFO, logger=bytecode_sweep.logger.name):
        threads = [threading.Thread(target=hermes_main._sweep_stale_bytecode_if_checkout_changed) for _ in range(2)]
        for thread in threads:
            thread.start()
        assert held.entered.wait(timeout=8)
        time.sleep(0.3)
        held.release.set()
        for thread in threads:
            thread.join(timeout=15)
    assert held.calls == 1
    assert sorted(_outcomes(caplog)) == ["swept", "waited_for_winner"]
    assert not _lock(repo).exists()


def test_a_loser_whose_wait_expires_goes_on_unswept_and_keeps_the_winners_lock(repo, purge, caplog):
    """Mutation: sweep once the wait expires -> ``purge.calls == 1`` and the stamp moves."""
    lock = _held_lock(repo)
    _sweep(caplog)
    assert purge.calls == 0
    assert _outcomes(caplog) == ["proceeded_unswept"]
    assert lock.exists()
    assert _stamped(repo) == OLD


@pytest.mark.parametrize(("age", "swept"), [(bytecode_sweep.LOCK_STALE_SECONDS + 60, 1), (0.0, 0)])
def test_only_a_stale_lock_is_broken(repo, purge, caplog, age, swept):
    """Mutation: drop the stale break -> the old lock is honoured (0 sweeps). Mutation: a stale
    threshold of 0 -> the fresh lock is broken (1 sweep)."""
    _held_lock(repo, age=age)
    _sweep(caplog)
    assert purge.calls == swept


def test_a_checkout_that_cannot_hold_a_lock_still_sweeps(repo, purge, monkeypatch, caplog):
    """A read-only root refuses the open. Mutation: answer UNAVAILABLE as CONTENDED -> 0 sweeps."""
    real_open = os.open

    def refusing(path, flags, *args, **kwargs):
        if Path(path) == _lock(repo):
            raise PermissionError(13, "read-only checkout root")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(bytecode_sweep.os, "open", refusing)
    _sweep(caplog)
    assert purge.calls == 1
    assert _stamped(repo) == NEW


def test_losing_the_reclaim_after_a_stale_break_is_still_contended(repo, purge, monkeypatch, caplog):
    """A third process claims in the gap after the stale lock is broken. Mutation: the second
    ``FileExistsError`` answers CLAIMED -> this process sweeps beside the real holder."""
    _held_lock(repo, age=bytecode_sweep.LOCK_STALE_SECONDS + 60)
    real_open = os.open

    def always_taken(path, flags, *args, **kwargs):
        if Path(path) == _lock(repo):
            raise FileExistsError(17, "claimed in the gap")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(bytecode_sweep.os, "open", always_taken)
    _sweep(caplog)
    assert purge.calls == 0
    assert _outcomes(caplog) == ["waited_for_winner"]


def test_a_held_lock_leaves_git_status_clean(monkeypatch, tmp_path):
    """The lock's directory ignores itself. Mutation: skip writing its ``.gitignore`` -> the lock
    shows as untracked."""
    root = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    lock = bytecode_sweep._lock_path(root)
    assert bytecode_sweep._claim_lock(lock) is bytecode_sweep._Claim.CLAIMED
    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert status == ""
