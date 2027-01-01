"""What a thread computed, in nanoseconds: the calling one's (``computed_here``) and any other's of this process
(``computed_by``). Differences mean something, a single value does not.

Windows counts a thread's time by its clock tick, so a short step has 0 or 15.6 ms there; its cycles it counts exactly.
Those are taken, at what this process used of each so far. The calls keep the interpreter's lock: each that let it go
cost the looks their turn, and with three threads at work one look came in 0.6 s.
"""

from __future__ import annotations

import ctypes
import functools
import sys
import time
from typing import Any

__layer__ = "models"
__all__ = ["computed_by", "computed_here"]

_THIS_THREAD, _THIS_PROCESS = ctypes.c_void_p(-2), ctypes.c_void_p(-1)


def computed_by(native: int) -> int | None:
    """None where it is not told, as for a thread that ended."""

    try:
        if sys.platform == "linux":
            return time.clock_gettime_ns((~native << 3) | 6)  # the kernel's name for it, safe for one that ended
        return _cycles_of(native) if sys.platform == "win32" else None
    except OSError:
        return None


@functools.cache
def _windows() -> Any:
    # MUTATION: ctypes.windll here, whose calls let the lock go, and on Windows nobody looks while threads compute.
    return ctypes.PyDLL("kernel32")


def _cycles_of(native: int) -> int | None:
    kernel = _windows()
    if not (thread := kernel.OpenThread(0x0800, False, native)):  # to ask about it, nothing else
        return None
    try:
        return _in_cycles(ctypes.c_void_p(thread))
    finally:
        kernel.CloseHandle(ctypes.c_void_p(thread))


def _in_cycles(thread: ctypes.c_void_p) -> int | None:
    cycles = ctypes.c_uint64()
    if not _windows().QueryThreadCycleTime(thread, ctypes.byref(cycles)):
        return None
    return int(cycles.value * _ns_a_cycle())


@functools.cache
def _ns_a_cycle() -> float:
    cycles = ctypes.c_uint64()
    _windows().QueryProcessCycleTime(_THIS_PROCESS, ctypes.byref(cycles))
    return time.process_time_ns() / max(1, cycles.value)


def _cycles_here() -> int:
    return _in_cycles(_THIS_THREAD) or 0


# MUTATION: the clock of ticks on Windows too, and test_a_short_step_has_its_own_computing_time finds none there.
computed_here = _cycles_here if sys.platform == "win32" else time.thread_time_ns
