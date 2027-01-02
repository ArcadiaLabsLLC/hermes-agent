"""What this process and the calling thread spent so far: computing in our code, computing in the system, and while Eternia
records a start (``wait_watch``) the calls that wait. A step of a start is the difference of two looks. Stdlib only."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable

#: ``(thread, process, its own)``: microseconds of user and system time, then what :data:`counted` tells. The own part is
#: None where the system does not tell a thread's.
Look = tuple[int, list[int], list[int] | None]

#: Of the process and of the calling thread, where a start is recorded.
counted: Callable[[], tuple[list[int], list[int]]] | None = None


def look() -> Look:
    process, own = _computed()
    if counted is not None:
        all_of_us, here = counted()
        process, own = process + all_of_us, None if own is None else own + here
    return threading.get_ident(), process, own


if sys.platform == "win32":
    import ctypes

    #: Windows counts user and system time by its clock tick: a short step has 0 or 15.6 ms.
    STEP_US = 15_625
    # PyDLL: a call that lets the interpreter's lock go waits for its turn again.
    _ask = ctypes.PyDLL("kernel32").GetThreadTimes
    _ask.argtypes = [ctypes.c_void_p, *(ctypes.POINTER(ctypes.c_uint64),) * 4]

    def _computed() -> tuple[list[int], list[int] | None]:
        all_of_us, times = os.times(), [ctypes.c_uint64() for _ in range(4)]  # created, ended, system, user
        known = _ask(ctypes.c_void_p(-2), *map(ctypes.byref, times))
        return ([int(all_of_us.user * 1e6), int(all_of_us.system * 1e6)],
                [times[3].value // 10, times[2].value // 10] if known else None)
else:
    import resource

    STEP_US = 1

    def _used(who: int) -> list[int]:
        used = resource.getrusage(who)
        return [int(used.ru_utime * 1e6), int(used.ru_stime * 1e6)]

    def _computed() -> tuple[list[int], list[int] | None]:
        thread = getattr(resource, "RUSAGE_THREAD", None)  # Linux alone
        return _used(resource.RUSAGE_SELF), None if thread is None else _used(thread)
