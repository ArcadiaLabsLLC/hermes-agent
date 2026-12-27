"""A chat owner, and the Eternia service, start without Python's memory sweeps.

A start makes half a million objects that stay: modules, classes, tool schemas. Python looks through all of them for
garbage again and again as they grow, one and a half seconds in all, and finds next to nothing. The sweeps come back by
themselves after :data:`SWEEPS_BACK_AFTER_S`, whatever the start did meanwhile; what nothing refers to is freed at once
as ever. Stdlib only: ``hermes_bootstrap`` calls this before the program's own modules are imported.
"""

from __future__ import annotations

import gc
import sys
import threading

#: Long enough for a start and its first message on a slow computer, short enough that little can pile up.
SWEEPS_BACK_AFTER_S = 30.0


def _starts_for_eternia(argv: list[str]) -> bool:
    return "--sessions-only" in argv or ("harness", "serve") in zip(argv, argv[1:])


def start_without_sweeps(argv: list[str] | None = None) -> bool:
    """Whether this process is one of the two and its sweeps wait."""
    if not _starts_for_eternia(sys.argv if argv is None else argv) or not gc.isenabled():
        return False
    gc.disable()
    # MUTATION: leave the timer out and test_the_sweeps_come_back_by_themselves waits in vain.
    back = threading.Timer(SWEEPS_BACK_AFTER_S, gc.enable)
    back.name, back.daemon = "memory-sweeps-back", True
    back.start()
    return True
