"""The fork's guard around upstream's launch-time bytecode sweep: the code-tree skip and the boot clock.

Upstream's ``main_web_build._sweep_stale_bytecode_if_checkout_changed`` clears ``__pycache__`` when
the checkout fingerprint moved. :func:`single_winner_sweep` wraps it so that a commit that moved no
runtime file (``agent_runtime.build_identity.build_identity.code_tree_unchanged``) is restamped and
keeps its bytecode, and the sweep's duration goes to the boot clock on every path. Two processes
sweeping one checkout at once each purge and recompile; that costs time, never correctness.
"""

from __future__ import annotations

import functools
import logging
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
    """Upstream's ``sweep`` behind the code-tree skip and the boot clock.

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
    if _code_tree_unchanged(PROJECT_ROOT, recorded, current):
        restamp()
        logger.info(
            "Checkout changed since last launch (%s -> %s): code tree unchanged, bytecode kept",
            recorded,
            current,
        )
        return
    sweep()


def _code_tree_unchanged(root: Path, recorded: str, current: str) -> bool:
    """Whether the two ``git:<ref>:<sha>`` fingerprints name commits with one code tree.

    ``agent_runtime.build_identity.build_identity`` is imported here, on the changed-checkout path only: the
    runtime package costs ~50 ms that an unchanged boot never pays. Any unanswerable side is False.
    """

    from agent_runtime.build_identity import code_tree_unchanged

    def sha(fingerprint: str) -> str:
        return fingerprint.rsplit(":", 1)[-1] if fingerprint.startswith("git:") else ""

    try:
        return code_tree_unchanged(root, sha(recorded), sha(current))
    except Exception as exc:
        logger.debug("code-tree comparison skipped: %s", exc)
        return False
