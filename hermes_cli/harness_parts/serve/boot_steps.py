"""The serve boot's one rule for its bookkeeping steps: a step that raises never fails the boot.

Every boot step but the socket lane's one exit is best effort by contract (a ``--service`` that
lost the ownership race serves nothing, ``boot_sockets``): the greeting blocks, the registry row,
the prunes, the sweeps and the prewarms each run through :func:`best_effort`, which hands back what
the step found or, when it raised, what the boot carries instead.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, TypeVar

__layer__ = "lanes"

__all__ = ["best_effort", "start_or_warn"]

T = TypeVar("T")


def best_effort(step: Callable[[], T], *, fallback: Callable[[BaseException], T] | T = None) -> T:
    """Run *step*; when it raises, return *fallback* (called with the exception when callable)."""

    try:
        return step()
    except Exception as exc:  # bookkeeping never fails a boot
        return fallback(exc) if callable(fallback) else fallback


def start_or_warn(start: Callable[[], Any], warning: str) -> Any:
    """Start one background worker; one that cannot start logs *warning* and the serve runs on.

    A warning, not a debug line: a worker that never started disables its lane for the life of
    this serve, and at debug level that fact was invisible in every live log (2026-08-09
    dispatch-lane investigation).
    """

    try:
        return start()
    except Exception:
        logging.getLogger(__name__).warning(warning, exc_info=True)
        return None
