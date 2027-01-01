"""While a recording runs: what its steps wait for, what computes that no step names, which loop answers nobody, and the
memory sweeps.

A thread of its own looks 25 times a second. Of a step that stands still it notes what its thread waits for: the
interpreter's lock, something outside (a file, a socket, a model, another thread) or not known. These are counts of looks,
never times. On Linux the kernel says what a thread waits at; elsewhere Python's own frames say it, and what they leave open
is not known. Names are those of our own modules and functions; whatever is not ours has none.
"""

from __future__ import annotations

import ctypes
import functools
import gc
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

__layer__ = "models"
__all__ = ["LOOK_S", "Looks"]

LOOK_S = 0.04
#: Every thread is asked what it computed at each third look: with a hundred of them it is most of the cost.
_ROUND = 3
#: Computed by a thread that waited again when it was asked.
UNSEEN = "unseen"
#: A loop that answered nobody for less is not told of. It is asked at a look, so a stretch looks up to one look shorter.
HELD_US = 50_000
#: Lines of these kinds handed over, the longest, and sweeps, the last.
KEPT_LINES, KEPT_SWEEPS = 250, 200
LOCK, OUTSIDE, UNKNOWN = 0, 1, 2
_SWEEPS = ("memory.sweep.young", "memory.sweep.middle", "memory.sweep.full")
_OURS = str(Path(__file__).resolve().parents[2]) + os.sep
_OUR_PLUGINS = ("eternia_harness", "eternia_lens")
#: What hands work to others: who works is above it.
_HANDS_ON = frozenset(("_run_once", "_run", "_worker", "_bootstrap_inner", "run", "_work", "_runner", "_timed", "_take", "<module>"))
#: Calls that wait for somebody, by the name of the frame that makes them.
_WAITS = frozenset(("select", "poll", "wait", "_wait_for_tstate_lock", "acquire", "accept", "recv", "recv_into", "read", "readline",
                    "sleep", "join", "connect", "get", "communicate", "result", "_recv_bytes"))


class Looks:
    """One recording's. *standing*: by thread, the innermost step open on it. *kept* says whether the recording still runs."""

    def __init__(self, kept: Callable[[], bool]) -> None:
        self.standing: dict[int, Any] = {}
        self._kept, self._over = kept, threading.Event()
        self.parts: dict[str, int] = {}  # microseconds computed in each function of ours, by the rounds that found it there
        self._computed: dict[int, int | None] = {}  # by thread, its processor time at the last round
        self._stood_at: dict[int, tuple[Any, int | None]] = {}  # and of one with a step, at the last look
        self._idents: dict[int, int] = {}
        self._says: dict[int, int] = {}  # Linux: where the kernel says what a thread waits at, kept open
        self._last_round = time.monotonic_ns()
        self._unnamed: dict[tuple[int, str], list[int]] = {}  # what goes on: [began, until, processor time, thread]
        self._lines: list[tuple[str, int, int, int | None, int, str | None]] = []
        self._loops: dict[int, _Loop | None] = {}
        self._sweeps: deque[tuple[int, int, int, int]] = deque(maxlen=KEPT_SWEEPS)
        self._swept_from, self.left_out, self.own_us = 0, 0, 0
        gc.callbacks.append(self._sweep)
        threading.Thread(target=self._look_on, name="insights-looks", daemon=True).start()

    def end(self) -> None:
        self._over.set()
        if self._sweep in gc.callbacks:
            gc.callbacks.remove(self._sweep)

    def lines(self) -> list[tuple[str, int, int, int | None, int, str | None]]:
        """``(name, began, ran, processor time, thread, the step inside it)`` in microseconds, oldest first."""

        going = [(f"unnamed.{name}", began, until - began, cpu, thread, None)
                 for (_, name), (began, until, cpu, thread) in list(self._unnamed.items())]
        longest = sorted([*list(self._lines), *going], key=lambda line: -line[2])
        self.left_out += max(0, len(longest) - KEPT_LINES)
        swept = [(_SWEEPS[which], began, ran, ran, thread, None) for which, began, ran, thread in list(self._sweeps)]
        return sorted([*longest[:KEPT_LINES], *swept], key=lambda line: line[1])

    # -- memory sweeps ------------------------------------------------------------------------------------------------

    def _sweep(self, what: str, about: dict[str, int]) -> None:
        # It may fall into any line of this process, one that holds a lock too: it takes none.
        now = time.monotonic_ns()
        if what == "start":
            self._swept_from = now
        elif self._swept_from:
            self._sweeps.append((min(about["generation"], 2), self._swept_from // 1000, (now - self._swept_from) // 1000,
                                 threading.get_native_id()))

    # -- the looks ----------------------------------------------------------------------------------------------------

    def _look_on(self) -> None:
        me, last, count = threading.get_native_id(), time.monotonic_ns(), 0
        while not self._over.wait(LOOK_S) and self._kept():
            now = time.monotonic_ns()
            try:
                frames = sys._current_frames()
                if count % _ROUND == 0:
                    self._go_round(me, frames, now)
                self._look(frames, now, now - last)
                frames = None  # held on to, they keep what their functions hold
            except Exception:  # a thread ended under the look, and its number may be another's now
                for native in list(self._says):
                    self._let_go(native)
            last, count = now, count + 1
            self.own_us = time.thread_time_ns() // 1000
        self.end()
        for native in list(self._says):
            self._let_go(native)

    def _look(self, frames: dict[int, Any], now_ns: int, passed_ns: int) -> None:
        """What the open steps wait for, and whether the loops still answer."""

        for native, loop in self._loops.items():
            if loop is not None and (frame := frames.get(self._idents[native])) is not None:
                loop.look(frame, self.standing.get(native), now_ns // 1000, self._held, native)
        for native, step in list(self.standing.items()):
            computed = _computed_ns(native)
            before, self._stood_at[native] = self._stood_at.get(native), (step, computed)
            if computed is not None and before is not None and before[0] is step and (computed - before[1]) * 2 > passed_ns:
                continue
            why = self._why(native, frames.get(self._idents.get(native, 0)))
            # MUTATION: leave this out and a step that ended under the look is said to have waited.
            if why is None or self.standing.get(native) is not step:
                continue
            while step is not None:
                step.stood[why] += 1
                step = step.outer

    def _why(self, native: int, frame: Any) -> int | None:
        """What the thread waits for now, None where it runs."""

        if sys.platform != "linux":
            return _why_by_its_frame(frame)
        # Opened once: with busy threads each call to the system costs this one its turn.
        if (says := self._says.get(native)) is None:
            says = self._says[native] = os.open(f"/proc/self/task/{native}/syscall", os.O_RDONLY | os.O_CLOEXEC)
        call = os.pread(says, 64, 0).split()
        if not call or call[0] == b"running":
            return None
        # A futex in the interpreter's own state is its lock; any other is a lock of the program, a queue or a pool.
        if len(call) > 1 and call[0] == _FUTEX and _INTERPRETER[0] <= int(call[1], 16) < _INTERPRETER[1]:
            return LOCK
        return OUTSIDE

    def _let_go(self, native: int) -> None:
        for kept in (self._computed, self._loops, self._idents, self._stood_at):
            kept.pop(native, None)
        if (says := self._says.pop(native, None)) is not None:
            os.close(says)

    def _go_round(self, me: int, frames: dict[int, Any], now_ns: int) -> None:
        """Every thread: what it computed since the last time, where in our code, and for what where no step says."""

        passed_us, self._last_round = (now_ns - self._last_round) // 1000, now_ns
        for thread in threading.enumerate():
            native = thread.native_id
            if native is None or native == me or (frame := frames.get(thread.ident or 0)) is None:
                continue
            if native not in self._loops:
                self._idents[native], self._loops[native] = thread.ident, _Loop.of(frame)
            computed = _computed_ns(native)
            before, self._computed[native] = self._computed.get(native), computed
            if computed is None or before is None or computed - before < 1_000_000:
                continue
            within, work = _whose(frame)
            if self._why(native, frame) == OUTSIDE:  # it computed since the last round and has done with it
                within = UNSEEN
            self.parts[within] = self.parts.get(within, 0) + (computed - before) // 1000
            if native not in self.standing:
                self._compute(native, work, now_ns // 1000, passed_us, (computed - before) // 1000)
        for native in self._computed.keys() - {thread.native_id for thread in threading.enumerate()}:
            self._let_go(native)
        self._tidy(now_ns // 1000)

    def _compute(self, native: int, name: str, now_us: int, passed_us: int, did_us: int) -> None:
        going = self._unnamed.get((native, name))
        if going is None:
            self._unnamed[native, name] = [now_us - passed_us, now_us, did_us, native]
        elif now_us - going[1] > 3 * passed_us:
            self._keep(f"unnamed.{name}", going[0], going[1] - going[0], going[2], native, None)
            going[:] = [now_us - passed_us, now_us, did_us, native]
        else:
            going[1], going[2] = now_us, going[2] + did_us

    def _held(self, began_us: int, ran_us: int, thread: int, by: str | None) -> None:
        if ran_us >= HELD_US:
            self._keep("loop.held", began_us, ran_us, None, thread, by)

    def _keep(self, *line: Any) -> None:
        self._lines.append(line)
        if len(self._lines) > 4 * KEPT_LINES:
            self._lines = sorted(self._lines, key=lambda each: -each[2])[:2 * KEPT_LINES]
            self.left_out += 2 * KEPT_LINES + 1

    def _tidy(self, now_us: int) -> None:
        for (native, name), going in list(self._unnamed.items()):
            if now_us - going[1] > 1_000_000:
                del self._unnamed[native, name]
                self._keep(f"unnamed.{name}", going[0], going[1] - going[0], going[2], native, None)


class _Loop:
    """An event loop, asked for a sign only while its thread is at work: one that sleeps answers at once."""

    def __init__(self, loop: Any) -> None:
        self._loop, self._asked, self._by = loop, 0, None

    @classmethod
    def of(cls, frame: Any) -> "_Loop | None":
        while frame is not None:
            if frame.f_code.co_name == "run_forever" and frame.f_code.co_filename.endswith("base_events.py"):
                return cls(frame.f_locals["self"])
            frame = frame.f_back
        return None

    def look(self, frame: Any, step: Any, now_us: int, held: Callable[..., None], thread: int) -> None:
        if frame.f_code.co_name == "select":
            return
        if self._asked:
            self._by = self._by or (step.name if step is not None else _whose(frame)[1])
            return
        self._asked, self._by = now_us, step.name if step is not None else _whose(frame)[1]

        def sign() -> None:
            asked, by = self._asked, self._by
            self._asked, self._by = 0, None
            held(asked, time.monotonic_ns() // 1000 - asked, thread, by)

        try:
            self._loop.call_soon_threadsafe(sign)
        except RuntimeError:  # it is closed
            self._asked = 0


_modules: dict[str, str | None] = {}


def _ours(file: str, names: dict[str, Any]) -> str | None:
    """The name of this module if it came with the program, None for any other: a plugin's own name is a person's choice,
    wherever it lies. The copy each agent's home has of a plugin counts under the one name."""

    if file in _modules:
        return _modules[file]
    name = str(names.get("__name__") or "")
    if name.startswith("hermes_plugins."):
        # A copy for one home is ``hermes_plugins.<plugin>__home_<digest>``, its modules below that.
        # MUTATION: keep the end of it and test_a_plugin_is_named_only_where_it_is_our_own finds the mark of a home.
        plugin, *within = name.split(".")[1:]
        plugin = plugin.partition("__home_")[0]
        ours = plugin in _OUR_PLUGINS and file.startswith(f"{_OURS}plugins{os.sep}{plugin.replace('_', '-')}{os.sep}")
        name = ".".join(("hermes_plugins", plugin, *within))
    else:
        place = file[len(_OURS):].removesuffix(".py").removesuffix(f"{os.sep}__init__").replace(os.sep, ".")
        ours = file.startswith(_OURS) and not name.startswith("plugins.") and name in ("__main__", place)
    _modules[file] = name if ours else None
    return _modules[file]


def _whose(frame: Any) -> tuple[str, str]:
    """The ``module:function`` of ours this thread is in, and the one it was given to do; where there is none, which part of
    Python's own library it is in, else ``other``."""

    within = given = None
    library = (frame.f_globals.get("__name__") or "").partition(".")[0]
    while frame is not None:
        code = frame.f_code
        if code.co_name in _HANDS_ON:
            if given is not None:
                break
        elif (module := _ours(code.co_filename, frame.f_globals)) is not None:
            given = f"{module}:{code.co_name}"
            within = within or given
        frame = frame.f_back
    library = library if library in sys.stdlib_module_names else "other"
    return within or library, given or library


# -- what a thread waits for --------------------------------------------------------------------------------------------


def _why_by_its_frame(frame: Any) -> int:
    """The thread that asks holds the lock: one that stands between two steps of Python, not in a call, waits for it."""

    if frame is None:
        return UNKNOWN
    if not _is_call(frame.f_code.co_code[frame.f_lasti]):
        return LOCK
    return OUTSIDE if frame.f_code.co_name in _WAITS else UNKNOWN


def _is_call(operation: int) -> bool:
    import dis

    return dis.opname[operation].startswith(("CALL", "WITH_EXCEPT", "FOR_ITER", "BINARY", "LOAD_ATTR", "INSTRUMENTED"))


_FUTEX = {"x86_64": b"202", "aarch64": b"98"}.get(os.uname().machine if hasattr(os, "uname") else "", b"-")


def _interpreters_state() -> tuple[int, int]:
    """Where CPython keeps its own state, which says its size itself (``_Py_DebugOffsets``); nowhere where it does not."""

    try:
        at = ctypes.addressof(ctypes.c_char.in_dll(ctypes.pythonapi, "_PyRuntime"))
        if ctypes.string_at(at, 8) != b"xdebugpy":
            return 0, 0
        return at, at + int.from_bytes(ctypes.string_at(at + 24, 8), sys.byteorder)
    except (ValueError, AttributeError, OSError):
        return 0, 0


_INTERPRETER = _interpreters_state() if sys.platform == "linux" else (0, 0)


def _computed_ns(native: int) -> int | None:
    """The processor time of a thread of this process, None where it is not told."""

    try:
        if sys.platform == "linux":
            return time.clock_gettime_ns((~native << 3) | 6)  # the kernel's name for it, safe for one that ended
        return _cycles_ns(native) if sys.platform == "win32" else None
    except OSError:
        return None


def _cycles_ns(native: int) -> int | None:
    """Windows counts a thread's time by its clock tick of 16 ms, and its cycles exactly: those, at what this process
    used of each so far."""

    kernel, cycles = ctypes.windll.kernel32, ctypes.c_uint64()
    if not (thread := kernel.OpenThread(0x0800, False, native)):  # to ask about it, nothing else
        return None
    try:
        if not kernel.QueryThreadCycleTime(ctypes.c_void_p(thread), ctypes.byref(cycles)):
            return None
    finally:
        kernel.CloseHandle(ctypes.c_void_p(thread))
    return int(cycles.value * _ns_a_cycle())


@functools.cache
def _ns_a_cycle() -> float:
    cycles = ctypes.c_uint64()
    ctypes.windll.kernel32.QueryProcessCycleTime(ctypes.c_void_p(-1), ctypes.byref(cycles))
    return time.process_time_ns() / max(1, cycles.value)
