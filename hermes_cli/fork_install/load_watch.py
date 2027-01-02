"""What each module costs this program when it loads, for Eternia's Insights: time, memory, who brought it in first and,
by the kind that was asked for, whether anything of it was seen running or Python's own exact memory.

Only for a start that Eternia records (:data:`ASKED`); otherwise this module is not even imported. It is in place before
the program's own packages are. Names and numbers, no path. The answer is :func:`what_loading_cost`.

Time is the loading thread's processor time. Memory is looked at where a load begins or ends: what came since the last
look goes to the module at work on that thread, so nothing counts twice and the parts add up to the whole. What another
thread took at the same time cannot be told from it: how much came while another computed too stands beside it. Something ran
when a function of it was called outside of every load: what a module or whoever imports it calls while loading, to
register itself or to make its classes, is part of the loading.
"""

from __future__ import annotations

import importlib._bootstrap as bootstrap
import importlib._bootstrap_external as files
import itertools
import logging
import os
import sys
import threading
import time
from types import FunctionType
from typing import Any

#: Taken out of the surroundings at once, so that no child records itself.
ASKED = "HERMES_RECORD_LOADS"
#: Time and the process's memory; what ran as well; Python's own memory, exact, which slows the start down.
KINDS = ("loads", "used", "memory")
#: No table of loads, only what every recorded start has besides: what it waits for (``wait_watch``).
WAITS = "waits"
#: The Pythons it was tried with. Another one starts unrecorded.
TRIED_WITH = ((3, 14),)
KEPT = 20_000
#: Nobody came for it: it stops listening then and keeps its rows.
LISTENS_S, AFTER_THE_FIRST_WORD_S = 600.0, 60.0
#: Others computed for longer than this between two looks: what came then may be theirs. Reading the clocks one after the
#: other, and a thread that only wakes to wait on, is less.
OTHERS_NS = 50_000
COLUMNS = ("package", "module", "began_us", "took_us", "own_us", "own_bytes", "by_package", "by_module", "used", "id", "parent",
           "thread", "outcome", "unsure_bytes")

_recorder: _Recorder | None = None
_refused: str | None = None
#: What this start waits for (``wait_watch.WaitWatch``).
waits: Any = None
#: The kind a program to come is to record: the serve that a restart starts, or this one with another Python.
_passed_on: str | None = None
_first_word: int | None = None


def record_if_asked(environ: Any, argv: list[str]) -> None:
    """Called at the door's import, when the value is there."""
    global _recorder, _refused, _passed_on, waits
    kind = environ.pop(ASKED, None)
    command = " ".join(argv[1:]) + " "
    # MUTATION: leave the launcher's mark out and test_only_a_start_that_eternia_records_is_recorded records a terminal's.
    if kind not in (*KINDS, WAITS) or environ.get("HERMES_LAUNCHER_SPAWNED") != "1" or _passed_on is not None:
        return
    if "harness serve recover " in command:
        _passed_on = kind if "--restart" in argv else None
    elif "harness serve " in command:
        _passed_on = kind
        from hermes_cli.fork_install.wait_watch import WaitWatch

        waits = WaitWatch()
        waits.begin()
        if kind == WAITS:
            return
        if not _as_it_was_tried():
            _refused = "python_not_known"
            logging.getLogger(__name__).warning("loads are not recorded: this Python loads modules in another way")
            return
        _recorder = _Recorder(kind)
        _recorder.begin()


def hand_on(environ: Any) -> None:
    """*environ* is that of the program to come (:data:`_passed_on`)."""
    if _passed_on is not None:
        environ[ASKED] = _passed_on


def recording_loads() -> bool:
    return _recorder is not None


def note_first_word() -> None:
    """A word of an answer goes out (``start_watch``)."""
    global _first_word
    if _first_word is None:
        from agent_runtime.observability import first_reached

        _first_word = first_reached("first word")
    if _recorder is not None:
        _recorder.first_word = _first_word


def what_loading_cost() -> dict[str, Any] | None:
    """Once: it ends the recording and frees it. The shape is ``runtime.jobs.record``'s ``loads``."""
    global _recorder
    recorder, _recorder = _recorder, None
    if recorder is None:
        return None if _refused is None else {"refused": _refused}
    recorder.end("stop")
    return recorder.told()


def _as_it_was_tried() -> bool:
    try:
        return (sys.version_info[:2] in TRIED_WITH and "_load_unlocked" in bootstrap._find_and_load_unlocked.__code__.co_names
                and bootstrap._load_unlocked.__code__.co_varnames[:1] == ("spec",)
                and files._LoaderBasics.exec_module.__code__.co_varnames[:2] == ("self", "module"))
    except AttributeError:
        return False


class _Recorder:
    def __init__(self, kind: str) -> None:
        self.kind, self.began, self.before = kind, time.monotonic_ns(), len(sys.modules)
        self.first_word: int | None = None
        self.ended: str | None = None
        self.rows: list[tuple] = []  # name, began, took, own computing, own bytes, its importer, file, id, parent, thread, outcome, unsure bytes
        self.left_out = self.cost = self.unassigned = 0
        self.ran: dict[str | None, int] = {}  # module -> when something of it ran first
        self.sees_what_runs, self._tool = False, None
        self._here, self._ids = threading.local(), itertools.count(1)
        self._lock = threading.RLock()  # what Python tidies up while it is held may be the first call that ends this
        self._at_work: list[list[list[Any]]] = []  # of each thread that ever loaded: its loads under way
        self._computed, self._all_computed = time.thread_time_ns, time.process_time_ns
        if sys.platform == "win32":  # its clock of threads steps by 15.6 ms
            from agent_runtime.observability import computed_by_all, computed_here

            self._computed, self._all_computed = computed_here, computed_by_all
        self._process, self.step = _own_memory()
        self._look = self._process
        if kind == "memory":
            import tracemalloc

            tracemalloc.start(1)
            self._look = lambda: tracemalloc.get_traced_memory()[0]
        self._last = self.unassigned = self._look()
        self._clocks = threading.get_ident(), self._computed(), self._all_computed()  # at the last look, and whose it was

    def begin(self) -> None:
        self._load, self._exec = bootstrap._load_unlocked, files._LoaderBasics.exec_module

        def load(spec):
            return self._around(spec, self._load, spec)

        def exec_module(loader, module):
            # What is not imported by its name, as a plugin is not. MUTATION: leave it out and
            # test_a_plugin_is_recorded_without_its_name has no row.
            loads = self._loads()
            if loads and loads[-1][0] == module.__name__:
                return self._exec(loader, module)
            return self._around(module.__spec__, self._exec, loader, module)

        self._put = load, exec_module
        bootstrap._load_unlocked, files._LoaderBasics.exec_module = self._put
        if self.kind == "used":
            self._see_what_runs()

    def end(self, how: str) -> None:
        with self._lock:
            if self.ended is not None:
                return
            self.ended, self.listened = how, time.monotonic_ns() - self.began
            self.counted, self.computed = self._look(), time.process_time_ns()
            self.unassigned += self.counted - self._last
        # Somebody may have put theirs around these since: then ours only pass on.
        if bootstrap._load_unlocked is self._put[0]:
            bootstrap._load_unlocked = self._load
        if files._LoaderBasics.exec_module is self._put[1]:
            files._LoaderBasics.exec_module = self._exec
        if self._tool is not None:
            sys.monitoring.free_tool_id(self._tool)
        self.process_bytes = self._process()
        if self.kind == "memory":
            sys.modules["tracemalloc"].stop()

    def _listens(self, now: int) -> bool:
        """It looks at the time where it is called, so nothing has to wake for it."""
        if self.ended is None:
            if self.first_word is not None and now - self.first_word > AFTER_THE_FIRST_WORD_S * 1e9:
                self.end("after_first_word")
            elif now - self.began > LISTENS_S * 1e9:
                self.end("ten_minutes")
        return self.ended is None

    def _loads(self) -> list[list[Any]]:
        try:
            return self._here.loads
        except AttributeError:
            loads = self._here.loads = []
            with self._lock:
                self._here.thread = len(self._at_work)
                self._at_work.append(loads)
            return loads

    def _around(self, spec, run, *args):
        began = time.monotonic_ns()
        if not self._listens(began):
            return run(*args)
        entered = self._computed()
        loads, brought_by, outcome = self._loads(), _importer(), "failed"
        parent = loads[-1] if loads else None
        mine = [spec.name, 0, 0, next(self._ids), 0]  # its name, computing that is not its own, its own bytes, its id, unsure bytes
        self._looked(loads)
        loads.append(mine)
        starts = self._computed()
        try:
            answer = run(*args)
            outcome = "loaded"
            return answer
        finally:
            ends = self._computed()
            self._looked(loads)
            loads.pop()
            row = (spec.name, began, time.monotonic_ns() - began, ends - starts - mine[1], mine[2], brought_by, spec.origin,
                   mine[3], parent and parent[3], self._here.thread, outcome, mine[4])
            left = self._computed()
            if parent is not None:
                # MUTATION: leave the recorder's own looks in and a package of many modules pays for them.
                parent[1] += left - entered
            with self._lock:
                self.cost += starts - entered + left - ends
                if len(self.rows) < KEPT:
                    self.rows.append(row)
                else:
                    # MUTATION: drop it unsaid and test_loads_above_the_limit_are_counted counts none.
                    self.left_out += 1
                    self.unassigned += mine[2]

    def _looked(self, loads: list[list[Any]]) -> None:
        with self._lock:
            if self.ended is not None:
                return
            now = self._look()
            came, self._last = now - self._last, now
            who, mine, everyone = self._clocks
            self._clocks = me, here, all_of_us = threading.get_ident(), self._computed(), self._all_computed()
            # MUTATION: count only the other loads and test_what_another_thread_took_meanwhile_is_said finds 20 MB for sure.
            alone = me == who and all_of_us - everyone - (here - mine) < OTHERS_NS
            at_work = [loads] if loads else [each for each in self._at_work if each]
            if len(at_work) == 1:
                at_work[0][-1][2] += came
                if not alone:
                    at_work[0][-1][4] += abs(came)
            else:  # no load, or several threads at once
                self.unassigned += came

    def _see_what_runs(self) -> None:
        monitoring = sys.monitoring
        if (tool := next((each for each in (3, 4) if monitoring.get_tool(each) is None), None)) is None:
            return
        disable, here, ran, now, frame = monitoring.DISABLE, self._here, self.ran, time.monotonic_ns, sys._getframe

        def runs(code, _offset):
            if not code.co_flags & 1 or code.co_name == "__annotate__":  # a module's or a class's body
                return disable
            # MUTATION: count these too and test_what_a_module_calls_while_it_loads_is_not_use finds it used.
            if getattr(here, "loads", None):
                return None
            name, at = frame(1).f_globals.get("__name__"), now()
            if code.co_name == "register" and str(name).startswith("hermes_plugins."):  # called right after the load
                return disable
            ran.setdefault(name, at)
            self._listens(at)
            return disable

        monitoring.use_tool_id(tool, "eternia-loads")
        monitoring.register_callback(tool, monitoring.events.PY_START, runs)
        monitoring.set_events(tool, monitoring.events.PY_START)
        self._tool, self.sees_what_runs = tool, True

    def told(self) -> dict[str, Any]:
        from agent_runtime.observability import package_and_owner, when_reached

        can_send, known = when_reached("can send"), self.step is not None or self.kind == "memory"
        packages: dict[tuple[str, str], int] = {}

        def place(name: str | None, file: str | None) -> tuple[int | None, str | None]:
            if name is None:
                return None, None
            package = package_and_owner(name, file or "")
            return packages.setdefault(package, len(packages)), None if package[0] == "hermes_plugins" else name

        with self._lock:
            rows = sorted(self.rows, key=lambda row: row[1])
        modules = [[*place(name, file), began // 1000, took // 1000, max(0, own) // 1000, size if known else None, *place(*by),
                    self._used(name, can_send), *rest] for name, began, took, own, size, by, file, *rest in rows]
        memory = {"counted_bytes": self.counted, "unassigned_bytes": self.unassigned} if known else {
            "counted_bytes": None, "unassigned_bytes": None}
        return {"kind": self.kind, "listened_us": self.listened // 1000, "ended": self.ended, "own_cost_us": self.cost // 1000,
                "modules_before": self.before, "left_out": self.left_out,
                "memory_is": "python" if self.kind == "memory" else "process", **memory,
                "process_bytes": None if self.step is None else self.process_bytes, "step_bytes": 1 if self.kind == "memory" else self.step,
                "process_cpu_us": self.computed // 1000, "cpu_is_estimate": sys.platform == "win32",
                "packages": [list(package) for package in packages], "columns": list(COLUMNS), "modules": modules}

    def _used(self, name: str, can_send: int | None) -> str | None:
        if not self.sees_what_runs:
            return None
        if (at := self.ran.get(name)) is None:
            return "not_seen" if _could_be_seen(sys.modules.get(name)) else None
        if can_send is None or at <= can_send:
            return "start"
        return "first_word" if self.first_word is None or at <= self.first_word else "later"


def _importer() -> tuple[str | None, str | None]:
    """The module whose line asked, and its file; None for the program itself."""
    at = sys._getframe(2)
    while at is not None:
        name = at.f_globals.get("__name__", "")
        if not name.startswith("importlib") and name != __name__ and "importlib" not in at.f_code.co_filename:
            return (None, None) if name == "__main__" else (name, at.f_code.co_filename)
        at = at.f_back
    return None, None


def _could_be_seen(module: Any) -> bool:
    """Whether it has a function of its own in Python, one of a class too. Only by what a thing is: asking one for a name
    it has not makes some look for it on the disk."""
    own = vars(module) if module is not None else {}
    for thing in list(own.values()):
        for each in list(vars(thing).values()) if isinstance(thing, type) and thing.__module__ == own.get("__name__") else (thing,):
            if isinstance(each, (staticmethod, classmethod)):
                each = each.__func__
            elif isinstance(each, property):
                each = each.fget
            if isinstance(each, FunctionType) and each.__globals__ is own:
                return True
    return False


def _own_memory() -> tuple[Any, int | None]:
    """A reading of the memory that is this process's alone, some microseconds each, and its step. Linux: resident and not
    shared with a file. Windows: what it was promised (``PrivateUsage``). No step: not told elsewhere."""
    if sys.platform == "linux":
        page, pread, statm = os.sysconf("SC_PAGE_SIZE"), os.pread, os.open("/proc/self/statm", os.O_RDONLY | os.O_CLOEXEC)

        def resident_alone() -> int:
            _size, resident, shared, *_rest = pread(statm, 96, 0).split()
            return (int(resident) - int(shared)) * page

        return resident_alone, page
    if sys.platform != "win32":
        return (lambda: 0), None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), *((name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
            "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage"))]

    ask = ctypes.PyDLL("kernel32").K32GetProcessMemoryInfo
    ask.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    counters, this_process = Counters(cb=ctypes.sizeof(Counters)), wintypes.HANDLE(-1)

    def promised() -> int:
        ask(this_process, ctypes.byref(counters), counters.cb)
        return counters.PrivateUsage

    return promised, 4096
