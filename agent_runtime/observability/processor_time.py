"""What a thread computed, in nanoseconds: the calling one's (``computed_here``), any other's of this process
(``computed_by``) and all of them together (``computed_by_all``). Differences mean something, a single value does not.

Windows counts a thread's time by its clock tick, so a short step has 0 or 15.6 ms there; its cycles it counts exactly.
Those are taken, at a rate measured once as this is loaded. The calls keep the interpreter's lock: each that let it go
cost the looks their turn, and with three threads at work one look came in 0.6 s.
"""

from __future__ import annotations

import ctypes
import functools
import sys
import time
from typing import Any

__layer__ = "models"
__all__ = ["computed_by", "computed_by_all", "computed_here"]

_THIS_THREAD = ctypes.c_void_p(-2)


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


def _cycles(thread: ctypes.c_void_p) -> int | None:
    cycles = ctypes.c_uint64()
    return cycles.value if _windows().QueryThreadCycleTime(thread, ctypes.byref(cycles)) else None


def _in_cycles(thread: ctypes.c_void_p) -> int | None:
    return None if (cycles := _cycles(thread)) is None else int(cycles * _NS_A_CYCLE)


def _ns_a_cycle() -> float:
    """Nine times 0.2 ms of work, and of those the middle: one that was interrupted says too much or too little. What the
    process used so far would say it too, but in ticks: 6 % off in a young one (measured), and 0 before the first."""

    rates = []
    for _ in range(9):
        cycles, began = _cycles(_THIS_THREAD) or 0, time.perf_counter_ns()
        while time.perf_counter_ns() - began < 200_000:
            pass
        passed = (_cycles(_THIS_THREAD) or 0) - cycles
        rates.append((time.perf_counter_ns() - began) / max(1, passed))
    return sorted(rates)[4]


# One rate for good: whole counts are multiplied, so another one later would spoil every difference across the change.
_NS_A_CYCLE = _ns_a_cycle() if sys.platform == "win32" else 0.0


def _cycles_of_all() -> int:
    cycles = ctypes.c_uint64()
    asked = _windows().QueryProcessCycleTime(ctypes.c_void_p(-1), ctypes.byref(cycles))
    return int(cycles.value * _NS_A_CYCLE) if asked else 0


def _cycles_here() -> int:
    return _in_cycles(_THIS_THREAD) or 0


# MUTATION: the clock of ticks on Windows too, and test_a_short_step_has_its_own_computing_time finds none there.
computed_here = _cycles_here if sys.platform == "win32" else time.thread_time_ns
computed_by_all = _cycles_of_all if sys.platform == "win32" else time.process_time_ns
