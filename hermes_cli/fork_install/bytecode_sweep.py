"""The fork's guard around upstream's launch-time bytecode sweep: only what changed goes, and the boot clock.

Upstream's ``main_web_build._sweep_stale_bytecode_if_checkout_changed`` clears every ``__pycache__`` when the checkout's
commit moved, because Python takes a source of the same size and the same second for unchanged. Git knows which sources
the two commits differ in, so :func:`single_winner_sweep` removes what was compiled from those and keeps the rest: a
start after a ``git pull`` by hand then compiles a handful of files, not all. Where git cannot name them, upstream's
sweep runs. The time goes to the boot clock on every path. Two processes that do this at once compile twice; that costs
time, never correctness.
"""

from __future__ import annotations

import functools
import glob
import logging
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from hermes_cli.fork_install.boot_clock import record_bytecode_sweep_ms

logger = logging.getLogger(__name__)


def single_winner_sweep(
    sweep: Callable[[], None],
    recorded_fingerprint: Callable[[Path], str],
    restamp: Callable[[], None],
) -> Callable[[], None]:
    """Upstream's ``sweep``, where git cannot name what changed, behind the boot clock.

    ``recorded_fingerprint(root)`` reads the stamp the last sweep wrote and ``restamp()`` writes the
    current one: upstream's own two helpers, passed in by its one fork line. Never raises.
    """

    @functools.wraps(sweep)
    def guarded() -> None:
        started = time.monotonic()
        try:
            _sweep_once(sweep, recorded_fingerprint, restamp)
        except Exception as exc:
            logger.debug("Stale-bytecode launch sweep failed: %s", exc)
        finally:
            record_bytecode_sweep_ms(int(max(0.0, time.monotonic() - started) * 1000))

    return guarded


def _sweep_once(
    sweep: Callable[[], None],
    recorded_fingerprint: Callable[[Path], str],
    restamp: Callable[[], None],
) -> None:
    from agent_runtime.upstream_doors import checkout_revision_fingerprint
    from hermes_cli.main import PROJECT_ROOT

    current = checkout_revision_fingerprint(PROJECT_ROOT)
    if not current:
        return  # non-git install: the ZIP update path clears explicitly
    recorded = recorded_fingerprint(PROJECT_ROOT)
    if recorded == current:
        return
    changed = _changed_files(PROJECT_ROOT, recorded, current)
    if changed is None:
        sweep()
        return
    from hermes_cli.main_web_build import _prune_dropped_directories

    removed = _forget_compiled(PROJECT_ROOT, changed)
    _prune_dropped_directories(PROJECT_ROOT, recorded)
    restamp()
    logger.info("Checkout changed since last launch (%s -> %s): %d compiled files removed, the others kept",
                recorded, current, removed)


def _changed_files(root: Path, recorded: str, current: str) -> list[str] | None:
    """The files that differ between two ``git:<ref>:<sha>`` fingerprints; None where git cannot tell."""
    from agent_runtime.vocabulary import run_git
    from hermes_cli._early_recovery import is_object_id

    commits = [fingerprint.rpartition(":")[2] for fingerprint in (recorded, current)]
    if not all(map(is_object_id, commits)):
        return None
    # --no-renames: a moved file is one that went and one that came.
    listed = run_git(["diff-tree", "-r", "--name-only", "--no-renames", "-z", *commits], repo=root, timeout=60, text=False)
    return [name for name in os.fsdecode(listed.stdout).split("\0") if name] if listed.returncode == 0 else None


def _forget_compiled(root: Path, changed: list[str]) -> int:
    """Remove what was compiled from *changed*, for every Python and optimization level."""
    removed = 0
    real_root = root.resolve()
    for source in (root / name for name in changed if name.endswith(".py")):
        cache = source.parent / "__pycache__"
        if cache.resolve() != real_root / cache.relative_to(root):
            continue  # a link leads out of the checkout
        # MUTATION: keep these and test_a_pull_by_hand_keeps_what_did_not_change runs the old code.
        for compiled in cache.glob(f"{glob.escape(source.stem)}.*.pyc"):
            compiled.unlink(missing_ok=True)
            removed += 1
        if not any(source.parent.glob("*.py")):
            shutil.rmtree(cache, ignore_errors=True)  # git left the folder for it: an empty package at the old place
    return removed
