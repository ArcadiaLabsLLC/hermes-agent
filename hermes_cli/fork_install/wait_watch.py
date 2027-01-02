"""What a start that Eternia records waits for: files, folders, its databases, connections, programs it starts and its own
pauses, each call counted and timed where Python makes it. Nothing of this is there in any other start
(``load_watch.record_if_asked``).

An audit hook would see an opening but not how long it took, tells nothing of a look at a file and stays for good. So the
functions themselves are put in a timer and given back at the end. Not seen: what other compiled code than SQLite does with
files itself, reading on in an open file or a long answer of a database, and who kept the function before this was in
place. While other threads compute, a call's time holds its wait for Python's one turn as well. A folder is named only
inside Hermes' own places; a program by its name, without what it was asked; another computer not at all.
"""

from __future__ import annotations

import builtins
import contextlib
import functools
import importlib._bootstrap_external as imports
import io
import os
import socket
import subprocess
import sys
import threading
import time
from types import BuiltinFunctionType
from typing import Any

from hermes_cli.fork_install import spent

KINDS = ("files_opened", "code_read", "libraries_loaded", "folders_listed", "looked_at", "changed", "forced_to_disk", "database", "pauses")
#: Of each kind how many and how long, then how many found nothing and how many asked for the same path again.
COLUMNS = (*(f"{kind}{what}" for kind in KINDS for what in ("", "_us")), "found_nothing", "again")
_NOTHING, _AGAIN = len(KINDS) * 2, len(KINDS) * 2 + 1
_DATABASE, _PAUSE = KINDS.index("database"), KINDS.index("pauses")
#: In ``os`` and in the system's module under it, which ``importlib`` asks itself.
_OF_THE_SYSTEM = {"open": 0, "listdir": 3, "scandir": 3, "stat": 4, "lstat": 4, "access": 4, "readlink": 4, "mkdir": 5, "rename": 5,
                  "replace": 5, "remove": 5, "unlink": 5, "rmdir": 5, "fsync": 6}
#: Compiled on Windows only; elsewhere they ask ``os.stat``.
_OF_PATHS = ("exists", "lexists", "isfile", "isdir", "islink", "isjunction", "_getfinalpathname")
_ABLE = (os.supports_dir_fd, os.supports_fd, os.supports_follow_symlinks, os.supports_effective_ids)
LISTENS_S, AFTER_THE_FIRST_WORD_S = 600, 60
PATHS_KEPT, ROWS_KEPT, FOLDERS_TOLD = 50_000, 500, 10
_LOOKS = KINDS.index("looked_at")
#: A start looks at files many ten thousand times: all are counted, and one in this many of a thread's is timed for the rest.
#: No power of two: what comes in rounds of eight would always be timed at the same place.
TIMED_ONE_IN = 17
_MISSED = 1 << 32  # one number for a path's calls and, above this, those that found nothing: nothing for a sweep to walk

_MISSING = (FileNotFoundError, NotADirectoryError)
_now = time.monotonic_ns


class WaitWatch:
    columns = COLUMNS

    def __init__(self) -> None:
        self.until, self.part = _now() + LISTENS_S * 10**9, 0
        self.left_out = 0
        # Until a message can go out, and after: of each kind how often a path was asked for, and how long that took.
        self.asked = [[{} for _ in KINDS] for _ in range(2)]
        self.took = [[{} for _ in KINDS] for _ in range(2)]
        self.connections: list[list[Any]] = []  # began, took, port or None for another computer, how it went
        self.programs: list[list[Any]] = []  # began, until it was there, until it was seen to have ended, name
        self._here, self._threads, self._lock = threading.local(), [], threading.Lock()
        self._put: list[tuple[Any, str, Any, Any]] = []

    def begin(self) -> None:
        for name, kind in _OF_THE_SYSTEM.items():
            if (run := getattr(os, name, None)) is not None:
                timed = self._looking(run) if kind == _LOOKS else self._timed(kind, run)
                self._swap(os, name, timed)
                self._swap(imports._os, name, timed)
                for able in _ABLE:
                    # MUTATION: leave it out and test_everything_is_given_back_and_works_meanwhile finds a stat that cannot.
                    if run in able:
                        able.add(timed)
        for name in _OF_PATHS:
            if isinstance(run := getattr(os.path, name, None), BuiltinFunctionType):
                self._swap(os.path, name, self._looking(run))
        opens = self._timed(0, io.open)
        self._swap(io, "open", opens)
        self._swap(builtins, "open", opens)
        self._swap(time, "sleep", self._timed(_PAUSE, time.sleep))
        self._swap(imports.FileLoader, "get_data", self._method(1, imports.FileLoader.get_data, lambda _loader, path: path))
        self._swap(imports.ExtensionFileLoader, "create_module", self._method(
            2, imports.ExtensionFileLoader.create_module, lambda _loader, spec: spec.origin))
        self._swap(socket.socket, "connect", self._connect(socket.socket.connect))
        self._swap(subprocess.Popen, "__init__", self._start(subprocess.Popen.__init__))
        for name in ("poll", "wait"):
            self._swap(subprocess.Popen, name, self._end_of_program(getattr(subprocess.Popen, name)))
        spent.counted = self.counted

    def end(self) -> None:
        with self._lock:
            self.until, put, self._put = -1, self._put, []
        for owner, name, timed, was in put:
            # Somebody may have put theirs around it since: then ours only passes on.
            if vars(owner).get(name) is timed:
                if was is None:
                    delattr(owner, name)
                else:
                    setattr(owner, name, was)
            for able in _ABLE:
                able.discard(timed)

    def _swap(self, owner: Any, name: str, timed: Any) -> None:
        self._put.append((owner, name, timed, vars(owner).get(name)))
        setattr(owner, name, timed)

    def _counts(self) -> list[int]:
        try:
            return self._here.counts
        except AttributeError:
            counts = self._here.counts = [0] * len(COLUMNS)  # of this thread alone, so none is lost between two
            with self._lock:
                self._threads.append(counts)
            return counts

    def add(self, kind: int, path: Any, took: int, found: bool) -> None:
        counts = self._counts()
        counts[kind * 2] += 1
        counts[kind * 2 + 1] += took
        if not found:
            counts[_NOTHING] += 1
        if kind != _PAUSE:
            self._asked_for(counts, kind, path, took, found)

    def _asked_for(self, counts: list[int], kind: int, path: Any, took: int, found: bool) -> None:
        if (path := _named(path)) is None:
            return
        asked = self.asked[self.part][kind]
        if before := asked.get(path, 0):
            counts[_AGAIN] += 1
        elif len(asked) >= PATHS_KEPT:
            self.left_out += 1
            return
        asked[path] = before + (1 if found else 1 + _MISSED)
        if took:
            of_kind = self.took[self.part][kind]
            of_kind[path] = of_kind.get(path, 0) + took

    def _looking(self, run: Any) -> Any:
        """For the calls there are most of, and most of them find nothing: as little beside each as can be."""
        here, number = self._here, _LOOKS * 2

        def looking(*args, **kwargs):
            if self.until < 0:
                return run(*args, **kwargs)
            try:
                counts = here.counts
            except AttributeError:
                counts = self._counts()
            counts[number] = count = counts[number] + 1
            path, asked = args[0] if args else None, self.asked[self.part][_LOOKS]
            if type(path) is not str:
                path = _named(path)
            if path is not None:
                if before := asked.get(path, 0):
                    counts[_AGAIN] += 1
                elif len(asked) >= PATHS_KEPT:
                    self.left_out += 1
                    path = None
                if path is not None:
                    asked[path] = before + 1
            # MUTATION: time each and test_every_look_is_counted_and_one_in_many_timed finds more.
            if count % TIMED_ONE_IN == 0:
                return self._one_in_many(run, args, kwargs, counts, asked, path)
            try:
                answer = run(*args, **kwargs)
            except _MISSING:
                _nothing_there(counts, asked, path)
                raise
            if answer is False:
                _nothing_there(counts, asked, path)
            return answer

        return _free(looking, run)

    def _one_in_many(self, run: Any, args: tuple, kwargs: dict, counts: list[int], asked: dict[str, int], path: str | None) -> Any:
        """The look that is timed for those before it."""
        began = _now()
        try:
            answer = run(*args, **kwargs)
        except _MISSING:
            _nothing_there(counts, asked, path)
            raise
        finally:
            took = (_now() - began) * TIMED_ONE_IN
            counts[_LOOKS * 2 + 1] += took
            if path is not None:
                of_kind = self.took[self.part][_LOOKS]
                of_kind[path] = of_kind.get(path, 0) + took
            if began > self.until:
                self.end()
        if answer is False:
            _nothing_there(counts, asked, path)
        return answer

    def _timed(self, kind: int, run: Any) -> Any:
        return _free(self._method(kind, run, lambda path=None, *_args, **_kwargs: path), run)

    def counted(self) -> tuple[list[int], list[int]]:
        here = self._counts()
        with self._lock:
            threads = list(self._threads)
        return _in_us([sum(each) for each in zip(*threads, strict=True)]), _in_us(here)

    def reached(self, name: str) -> None:
        if name == "can send":
            self.part = 1
        elif name == "first word":
            self.until = min(self.until, _now() + AFTER_THE_FIRST_WORD_S * 10**9)

    def _method(self, kind: int, run: Any, path_of: Any) -> Any:
        @functools.wraps(run)
        def timed(*args, **kwargs):
            began, found = _now(), True
            if began > self.until:
                self.end()
                return run(*args, **kwargs)
            try:
                return run(*args, **kwargs)
            except _MISSING:
                found = False
                raise
            finally:
                if self.until > 0:
                    self.add(kind, path_of and path_of(*args), _now() - began, found)

        return timed

    def _row(self, rows: list[list[Any]], row: list[Any]) -> list[Any]:
        if _now() <= self.until:
            if len(rows) < ROWS_KEPT:
                rows.append(row)
            else:
                self.left_out += 1
        return row

    @contextlib.contextmanager
    def _connecting(self, address: Any):
        row = self._row(self.connections, [_now(), None, _port_here(address), None])
        try:
            yield
            row[3] = "answered"
        except ConnectionRefusedError:
            row[3] = "refused"
            raise
        except TimeoutError:
            row[3] = "no_answer"
            raise
        except BaseException:
            row[3] = "failed"
            raise
        finally:
            row[1] = _now() - row[0]

    def _connect(self, run: Any) -> Any:
        @functools.wraps(run)
        def connect(sock, address):
            # One that does not wait is asyncio's: its whole connection is timed in around_asyncio.
            if sock.family not in (socket.AF_INET, socket.AF_INET6) or sock.type != socket.SOCK_STREAM or sock.gettimeout() == 0:
                return run(sock, address)
            with self._connecting(address):
                return run(sock, address)

        return connect

    def around_asyncio(self, module: Any) -> None:
        run = module.BaseEventLoop._connect_sock

        @functools.wraps(run)
        async def connect_sock(loop, exceptions, addr_info, *args, **kwargs):
            with self._connecting(addr_info[4]):
                return await run(loop, exceptions, addr_info, *args, **kwargs)

        self._swap(module.BaseEventLoop, "_connect_sock", connect_sock)

    def around_sqlite(self, module: Any) -> None:
        """A question up to its first row, a write with its waiting for the disk, the opening and the closing."""
        timed = functools.partial(self._method, _DATABASE)

        class Cursor(module.Cursor):
            execute, executemany = timed(module.Cursor.execute, None), timed(module.Cursor.executemany, None)
            executescript = timed(module.Cursor.executescript, None)

        @functools.cache
        def timing(kind: type) -> type:
            """A connection of *kind*, which may be the caller's own."""
            class Connection(kind):
                commit, close, __exit__ = timed(kind.commit, None), timed(kind.close, None), timed(kind.__exit__, None)
                # They ask no cursor of ours, so nothing counts twice.
                execute, executemany = timed(kind.execute, None), timed(kind.executemany, None)
                executescript = timed(kind.executescript, None)

                def cursor(self, factory=Cursor):
                    return super().cursor(factory)

            Connection.__name__, Connection.__qualname__ = kind.__name__, kind.__qualname__
            return Connection

        opened = timed(was := module.connect, None)

        @functools.wraps(was)
        def connect(*args, **kwargs):
            # MUTATION: leave a caller's own kind of connection out and test_a_start_says_what_it_waited_for misses its question.
            if len(args) < 6 and self.until > 0 and isinstance(kind := kwargs.get("factory", module.Connection), type):
                kwargs["factory"] = timing(kind)
            return opened(*args, **kwargs)

        self._swap(module, "connect", connect)

    def _start(self, run: Any) -> Any:
        @functools.wraps(run)
        def start(program, args, *more, **kwargs):
            row = program._eternia_row = self._row(self.programs, [_now(), None, None, _program(args)])
            try:
                return run(program, args, *more, **kwargs)
            finally:
                row[1] = _now() - row[0]

        return start

    def _end_of_program(self, run: Any) -> Any:
        @functools.wraps(run)
        def seen(program, *args, **kwargs):
            answer = run(program, *args, **kwargs)
            if answer is not None and (row := getattr(program, "_eternia_row", None)) is not None and row[2] is None:
                row[2] = _now() - row[0]
            return answer

        return seen

    def told(self) -> dict[str, Any]:
        """``runtime.jobs.record``'s ``waits``, in whole microseconds: the folders with the most calls and those that took
        longest, the connections and the programs. It ends the watch."""
        self.end()
        folders, places = ({}, {}), _places()
        of_folder = functools.cache(lambda folder: _place(folder, places))
        for folders_of, of_part, took in zip(folders, self.asked, self.took, strict=True):
            for kind, asked in enumerate(of_part):
                for path, calls in asked.copy().items():
                    sums = folders_of.setdefault(of_folder(path if kind == 3 else os.path.dirname(path)), [0, 0, 0])
                    sums[0] += calls % _MISSED
                    sums[1] += took[kind].get(path, 0)
                    sums[2] += calls // _MISSED
        most = []
        for part in folders:
            ranked = [sorted(part, key=lambda place, by=by, part=part: -part[place][by])[:FOLDERS_TOLD] for by in (0, 1)]
            most.append([[*place, calls, ns // 1000, nothing] for place, (calls, ns, nothing) in
                         sorted(part.items(), key=lambda item: -item[1][1]) if place in ranked[0] or place in ranked[1]])
        return {"folder_columns": ["place", "folder", "calls", "took_us", "found_nothing"],
                "folders_until_can_send": most[0], "folders_after": most[1],
                "connections": [[began // 1000, took and took // 1000, port, how] for began, took, port, how in self.connections],
                "programs": [[began // 1000, there and there // 1000, ran and ran // 1000, name]
                             for began, there, ran, name in self.programs],
                "timed_one_in": {"looked_at": TIMED_ONE_IN}, "left_out": self.left_out}


def _named(path: Any) -> str | None:
    """None for a file that is open already and is asked for by its number."""
    if type(path) is str:
        return path
    try:
        return None if isinstance(path, int) else os.fsdecode(path)
    except TypeError:
        return None


def _nothing_there(counts: list[int], asked: dict[str, int], path: str | None) -> None:
    counts[_NOTHING] += 1
    if path is not None:
        asked[path] += _MISSED


def _free(timed: Any, run: Any) -> Any:
    """*timed* in the place of a compiled function: kept in a class it gets no object before its path."""
    functools.update_wrapper(timed, run)
    return staticmethod(timed)


def _in_us(counts: list[int]) -> list[int]:
    return [each // 1000 if at % 2 and at < _NOTHING else each for at, each in enumerate(counts)]


def _port_here(address: Any) -> int | None:
    host = str(address[0])
    return address[1] if host in ("localhost", "::1") or host.startswith(("127.", "::ffff:127.")) else None


def _program(args: Any) -> str:
    """Its name alone. A whole line for a shell may hold anything: only its first word counts."""
    if not isinstance(args, (str, bytes, os.PathLike)):
        name = os.fsdecode(next(iter(args), ""))
    else:
        name = os.fsdecode(args).lstrip()
        name = name[1:].partition('"')[0] if name.startswith('"') else name.partition(" ")[0]
    return os.path.basename(name.replace("\\", "/"))[:60]


def _places() -> list[tuple[str, str]]:
    from hermes_constants import get_default_hermes_root, get_hermes_home

    runtime = os.environ.get("HERMES_AGENT_RUNTIME_ROOT")
    found = {"hermes_home": (get_default_hermes_root(), get_hermes_home()), "hermes_runtime": (runtime,) if runtime else (),
             "python": (sys.prefix, sys.base_prefix),
             "hermes_code": (os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),)}
    places = {(_plain(place), name) for name, each in found.items() for place in each}
    # A program that is asked for by its name alone is looked for in each of these.
    places |= {(_plain(place), "program_search") for place in os.environ.get("PATH", "").split(os.pathsep)
               if place and not any(_plain(place) == known for known, _name in places)}
    if sys.pycache_prefix:  # compiled code kept apart has the whole path of its source there
        # MUTATION: call all of it python and test_what_a_start_waited_for_is_told_without_what_is_private finds the path.
        places |= {(_plain(os.path.join(sys.pycache_prefix, os.path.splitdrive(place)[1].lstrip(os.sep))), name) for place, name in places}
    return sorted(places, key=lambda place: -len(place[0]))


def _plain(path: Any) -> str:
    return os.path.normcase(os.path.abspath(path)).removeprefix("\\\\?\\")


def _place(folder: str, places: list[tuple[str, str]]) -> tuple[str, str | None]:
    folder = _plain(folder or ".")
    for root, name in places:
        if folder == root or folder.startswith(root.rstrip(os.sep) + os.sep):
            return name, None if name == "program_search" else folder[len(root):].strip(os.sep).replace(os.sep, "/")
    # A path that is resolved has each folder above it looked at.
    if any(root.startswith(folder.rstrip(os.sep) + os.sep) for root, _name in places):
        return "above_these", None
    # MUTATION: name it as well and test_what_a_start_waited_for_is_told_without_what_is_private finds it.
    return "elsewhere", None
