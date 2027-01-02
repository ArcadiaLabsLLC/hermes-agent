"""What this process keeps in memory, by kind: read when the page asks, and as the growth between a recording's ends.

Counts and ``private`` are exact. ``estimated`` is the room that what hangs on a thing takes (:func:`_room`), each object
counted once and with the first that leads to it; no stack, no library's own memory (a database's page cache) is in it:
``libraries`` is about what that is, all of it together.
``memory`` is all this process has in memory in parts that add up, so that a rise has a name (:func:`_memory`). Agents are
numbers in the order they came. Nothing is imported for it: a module that is not loaded keeps nothing, and a thing is asked
for its type, never for its class. The stand-ins of a library load what they stand for when they are asked that: the look
itself once loaded 1,263 modules, 44 MB for good (measured).
"""

from __future__ import annotations

import bisect
import collections
import ctypes
import gc
import os
import re
import sys
import threading
import time
import types
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any

from agent_runtime.observability.loaded_code import named_module, package_and_owner, plugin_kind

__layer__ = "models"
__all__ = ["Growth", "what_is_kept"]

#: Lists handed over, the largest.
KEPT_LISTS = 25
_SMALL = 100_000
_LISTS = (dict, list, set, collections.deque)
_NOT_ITS_OWN = (types.ModuleType, type, threading.Thread, types.FrameType, types.GeneratorType, types.CoroutineType)
#: What the parts of an agent known by name are called; any other large one goes by the name it has in the program.
_KINDS_OF_AN_AGENT = {"_session_messages": "messages", "tools": "tools", "_cached_system_prompt": "prompts",
                      "_cached_system_prompt_static": "prompts"}
#: What is found by its name, or not at all. An update that renames one turns test_what_insights_looks_up_is_there red.
RUNNER, BUILT_AGENTS, AGENTS_OF_HOMES = "_gateway_runner_ref", "_agent_cache", "_plugin_managers_by_home"


def _is(thing: Any, kinds: Any) -> bool:
    # MUTATION: ask isinstance and test_a_look_loads_nothing finds a module more.
    return issubclass(type(thing), kinds)


def _room(thing: Any) -> tuple[int, int]:
    """What *thing* takes in memory, and how much of it lies with the C library: Python keeps what is up to 512 bytes itself.
    Both hand out 16 bytes at a time. What a list, a set or a dictionary holds lies apart from it."""

    try:
        size = sys.getsizeof(thing, 0)
    except Exception:  # noqa: BLE001 - an object that cannot say weighs nothing
        return 0, 0
    if size <= 512:
        return (size + 15) & ~15, 0
    large = (size - type(thing).__basicsize__ if _is(thing, _LISTS) else size) + 23 & ~15
    return (size + 23) & ~15, large if large > 512 else 0


class _NamesInCode:
    """The names a function gives its own things: a list and a byte each that its code keeps and no size of it tells. Equal
    lists of one file are one. Asked for as a list, Python would keep another copy of it with the code for good."""

    def __init__(self) -> None:
        self._file, self._there = "", set()

    def room(self, code: types.CodeType) -> int:
        if code.co_filename is not self._file:
            self._file, self._there = code.co_filename, set()
        names = []
        try:
            while True:
                names.append(code._varname_from_oparg(len(names)))
        except (IndexError, AttributeError):  # the last was there, or an update took the question away
            pass
        if not names:
            return 0
        room, listed = (len(names) + 48) & ~15, tuple(names)
        # MUTATION: count each list and test_the_names_in_code_are_weighed finds one list four times.
        if listed not in self._there:
            self._there.add(listed)
            room += _room(listed)[0]
        return room


def _python_names() -> tuple[int, int]:
    """How many names and short texts Python keeps once for all, and about what its table of them takes beside them: it
    says the number alone, and the table is a dictionary."""

    count = getattr(sys, "getunicodeinternedsize", lambda: 0)()
    places = 8
    while places * 2 // 3 < count:
        places *= 2
    return count, places * (1 if places <= 128 else 2 if places <= 32768 else 4) + places * 2 // 3 * 16


class _Seen:
    """Which objects were seen: one bit for each 16 bytes of memory, which is where objects can begin. A set of a million
    addresses left the chats' process 54 MB larger for good (measured); this takes under one percent of what it looks at."""

    def __init__(self) -> None:
        self._parts: dict[int, bytearray] = {}

    def add(self, thing: Any) -> bool:
        """Whether *thing* is new here."""

        place = id(thing) >> 4
        part = self._parts.get(place >> 16)
        if part is None:
            part = self._parts[place >> 16] = bytearray(8192)
        at, bit = (place >> 3) & 8191, 1 << (place & 7)
        if part[at] & bit:
            return False
        part[at] |= bit
        return True


class _GivesWay:
    """Lets everybody else go first. Weighing computes without a pause, and whoever wants to go on meanwhile waits out the
    interpreter's whole turn each time: a chat's first word took five seconds instead of a third of one (measured)."""

    #: Objects weighed in one go: about a millisecond.
    AT_ONCE = 400

    def __init__(self, patience_s: float) -> None:
        self._patience, self._others = patience_s, self._computed()

    @staticmethod
    def _computed() -> float:
        return time.process_time() - time.thread_time()

    def __call__(self) -> None:
        time.sleep(0.0002)
        # MUTATION: never wait longer and test_it_waits_while_somebody_else_works reddens.
        while (others := self._computed()) - self._others > 0.0002 and self._patience > 0:
            self._others = others
            time.sleep(0.005)
            self._patience -= 0.005
        self._others = others


class _Weighing:
    """Weighs things one after another; what an earlier one led to is not counted again."""

    def __init__(self, built: list[tuple[int, Any]], patience_s: float) -> None:
        self._give_way, self._weighed = _GivesWay(patience_s), 0
        self.seen, self._names = _Seen(), _NamesInCode()
        #: Of all that was weighed, what lies with the C library.
        self.large = 0
        for _, agent in built:
            self.seen.add(agent)
        # An agent and the gateway are weighed by themselves, whatever leads to them.
        self._stop = (*_NOT_ITS_OWN, *(kind for module, name in (("run_agent", "AIAgent"), ("gateway.run", "GatewayRunner"))
                                       if isinstance(kind := getattr(sys.modules.get(module), name, None), type)))

    def weigh(self, *things: Any) -> int:
        weight, todo, new = 0, list(things), self.seen.add
        while todo:
            thing = todo.pop()
            kind = type(thing)
            text = kind is str or kind is bytes  # four of ten objects, and nothing hangs on one
            if not text and _is(thing, self._stop):
                continue
            # A module's own names belong to the module, not to each function of it.
            if kind is dict and "__name__" in thing and "__builtins__" in thing:
                continue
            if not new(thing):
                continue
            room, large = _room(thing)
            weight += room
            self.large += large
            if not text:
                todo.extend(gc.get_referents(thing))
            if kind is types.CodeType:
                # Python's tidying up does not follow a function's code, so it is not among them: 30 MB and more.
                # MUTATION: leave it out and test_a_functions_code_is_weighed_with_it finds next to nothing.
                weight += self._names.room(thing)
                todo += (thing.co_consts, thing.co_names, thing.co_linetable, thing.co_exceptiontable, thing.co_filename, thing.co_qualname)
            self._weighed += 1
            if self._weighed % _GivesWay.AT_ONCE == 0:
                self._give_way()
        return weight

    def module(self, module: types.ModuleType) -> int:
        """What the module defines itself: a class or function it only imported is its maker's."""

        names = vars(module)
        weight, large = _room(names)
        self.large += large
        for thing in list(names.values()):
            if _is(thing, (type, types.FunctionType)) and getattr(thing, "__module__", None) != module.__name__:
                continue
            weight += self.weigh(thing)
            if _is(thing, type) and self.seen.add(thing):
                room, large = _room(thing)
                self.large += large
                weight += room + self.weigh(*gc.get_referents(thing))
        return weight


def _private() -> int | None:
    """What this process alone holds, in bytes: what it would give back if it ended."""

    try:
        if sys.platform == "linux":
            lines = Path("/proc/self/smaps_rollup").read_text(encoding="ascii").splitlines()
            return sum(int(line.split()[1]) * 1024 for line in lines if line.startswith(("Private_Clean:", "Private_Dirty:")))
        import psutil

        return int(psutil.Process().memory_full_info().uss)
    except Exception:  # noqa: BLE001 - not said is an answer
        return None


def _memory() -> dict[str, int] | None:
    """All of this process that is in memory, in bytes and in parts that add up; None where the system does not say.

    ``objects``: in use by Python and by libraries. ``threads``: their stacks. ``free``: given back by the program and kept by
    the two that hand memory out; what of that is in memory is not said, so it is never more than what the others leave.
    ``files_shared``: of program and library files, what another process has open too; ``files_here``: what none has. That
    other process may end, and a part goes from the one to the other without anything having grown. Elsewhere than on Linux
    only what it shares is told from what it does not."""

    if sys.platform != "linux":
        try:
            import psutil
        except ImportError:
            return None
        try:
            said = psutil.Process().memory_full_info()
        except (psutil.Error, OSError):
            return None
        return {"not_named": int(said.uss), "files_shared": max(0, int(said.rss - said.uss))}
    try:
        kb = {name: int(value) * 1024 for name, value in re.findall(r"(?m)^(\w+): +(\d+) kB", Path("/proc/self/smaps_rollup").read_text(encoding="ascii"))}
        own, files = kb["Anonymous"], kb["Rss"] - kb["Anonymous"]
        here = min(files, max(0, kb["Private_Clean"] + kb["Private_Dirty"] - own))
        in_use, free = (sum(each) for each in zip(_pythons_own(), _the_c_librarys(), strict=True))
        threads = _stacks()
    except (OSError, KeyError, ValueError, AttributeError):
        return None
    threads = min(threads, own)
    objects = min(in_use, own - threads)
    rest = own - threads - objects
    return {"objects": objects, "threads": threads, "free": min(free, rest), "not_named": max(0, rest - free),
            "files_here": here, "files_shared": files - here}


def _pythons_own() -> tuple[int, int]:
    """In use and free of what Python keeps for objects of up to 512 bytes: it says so itself, into a file."""

    libc, text, size = ctypes.CDLL(None), ctypes.c_char_p(), ctypes.c_size_t()
    libc.open_memstream.restype = ctypes.c_void_p
    file = ctypes.c_void_p(libc.open_memstream(ctypes.byref(text), ctypes.byref(size)))
    try:
        ctypes.pythonapi._PyObject_DebugMallocStats(file)
    finally:
        libc.fclose(file)
    said = ctypes.string_at(text, size.value).decode("ascii", "replace")
    libc.free(text)
    arenas, used = (int(found[1].replace(",", "")) for found in (
        re.search(r"bytes/arena += +([\d,]+)", said), re.search(r"bytes in allocated blocks += +([\d,]+)", said)) if found)
    return used, arenas - used


def _the_c_librarys() -> tuple[int, int]:
    """The same of everything larger and of what libraries ask for themselves."""

    class Said(ctypes.Structure):
        _fields_ = [(name, ctypes.c_size_t) for name in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks",
                                                         "uordblks", "fordblks", "keepcost")]

    ask = ctypes.CDLL(None).mallinfo2
    ask.restype = Said
    said = ask()
    return said.uordblks + said.hblkhd, said.fordblks


def _in_use_of_the_c_library() -> int | None:
    try:
        return _the_c_librarys()[0] if sys.platform == "linux" else None
    except AttributeError:  # a C library that does not say
        return None


def _stacks() -> int:
    """What the threads' stacks have in memory. The system says where a thread that waits stands on its own; one that computes
    just now is left out."""

    stands = []
    for native in os.listdir("/proc/self/task"):
        try:
            words = Path(f"/proc/self/task/{native}/syscall").read_text(encoding="ascii").split()
        except OSError:
            continue
        if len(words) > 2:
            stands.append(int(words[-2], 16))
    stands.sort()
    size, inside = 0, False
    for line in Path("/proc/self/smaps").read_text(encoding="utf-8", errors="replace").splitlines():
        if mapped := re.match(r"([0-9a-f]+)-([0-9a-f]+) ", line):
            at = bisect.bisect_left(stands, int(mapped[1], 16))
            inside = at < len(stands) and stands[at] < int(mapped[2], 16)
        elif inside and line.startswith("Anonymous:"):
            size += int(line.split()[1]) * 1024
    return size


def _store_files() -> int | None:
    """How often a database file, its log or its index is open here; None where the system does not say it cheaply."""

    if sys.platform != "linux":
        return None
    count = 0
    for name in os.listdir("/proc/self/fd"):
        try:
            count += os.readlink(f"/proc/self/fd/{name}").endswith((".db", ".db-wal", ".db-shm"))
        except OSError:
            continue
    return count


def _built() -> list[tuple[int, Any]] | None:
    """Each agent built for a chat, with its person's number: those of one home share it. None where they are not found."""

    gateway = sys.modules.get("gateway.run")
    if gateway is None or (runner := getattr(gateway, RUNNER, lambda: gateway)()) is None:
        return []  # no chat can have begun
    if (cache := getattr(runner, BUILT_AGENTS, None)) is None:
        return None
    numbers: dict[Any, int] = {}
    found = []
    for entry in list(cache.values()):
        agent = entry[0] if isinstance(entry, tuple) and entry else entry
        if "_session_db" in getattr(agent, "__dict__", ()):  # else its place is kept while it is built
            home = getattr(getattr(agent._session_db, "scope", None), "hermes_home_key", None)
            found.append((numbers.setdefault(home, len(numbers) + 1), agent))
    return found


def _messages(agent: Any) -> int:
    return len(getattr(agent, "_session_messages", None) or ())


def _counts(built: list[tuple[int, Any]] | None) -> dict[str, int | None]:
    plugins = sys.modules.get("hermes_cli.plugins")
    homes = () if plugins is None else getattr(plugins, AGENTS_OF_HOMES, None)
    return {"agents": None if homes is None else len(homes), "built": None if built is None else len(built),
            "messages": None if built is None else sum(_messages(agent) for _, agent in built), "threads": threading.active_count(),
            "store_files": _store_files()}


def _by_agent(built: list[tuple[int, Any]], weighing: _Weighing) -> list[dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for number, agent in built:
        row = rows.setdefault(number, {"agent": number, "built": 0, "messages": 0, "estimated": collections.Counter(rest=0)})
        row["built"] += 1
        row["messages"] += _messages(agent)
        for name, part in sorted(vars(agent).items(), key=lambda each: each[0] not in _KINDS_OF_AN_AGENT):
            weight = weighing.weigh(part)
            # MUTATION: call every other part the rest and test_a_part_nobody_named_goes_by_its_own_name does not find it.
            row["estimated"][_KINDS_OF_AN_AGENT.get(name) or (name if weight >= _SMALL else "rest")] += weight
    return [{**row, "estimated": dict(row["estimated"])} for row in rows.values()]


def _whose(module: types.ModuleType) -> tuple[str, str]:
    file = vars(module).get("__file__")
    return package_and_owner(vars(module).get("__name__", ""), file if isinstance(file, str) else "")


def _copies(weighing: _Weighing, code: collections.Counter[tuple[str, str]]) -> list[dict[str, Any]]:
    """Files loaded as more than one module. One copy beside the first is weighed and stands for the others; the first is
    *code* like any other."""

    by_file: dict[str, dict[int, types.ModuleType]] = {}
    for module in list(sys.modules.values()):
        if _is(module, types.ModuleType) and isinstance(file := vars(module).get("__file__"), str):
            by_file.setdefault(file, {})[id(module)] = module
    rows: dict[str, dict[str, Any]] = {}
    for file, same in by_file.items():
        if len(same) < 2:
            continue
        first, second, *_ = same.values()
        code[_whose(first)] += weighing.module(first)
        name = plugin_kind(file) or named_module(file, vars(first)) or "other"
        row = rows.setdefault(name, {"name": name, "files": 0, "copies": 0, "extra": 0, "estimated": 0})
        row["files"] += 1
        row["copies"] = max(row["copies"], len(same))
        row["extra"] += len(same) - 1
        before = weighing.large
        row["estimated"] += weighing.module(second) * (len(same) - 1)
        weighing.large += (weighing.large - before) * (len(same) - 2)
    return sorted(rows.values(), key=lambda row: -row["estimated"])


def _entries(thing: Any) -> int:
    """How many, past a length of its own: the table of settings reads every provider's files when it is asked for one."""

    return next(kind for kind in _LISTS if _is(thing, kind)).__len__(thing)


def _lists() -> dict[tuple[str, str], Any]:
    """Every list a module holds, by module and name."""

    found, seen = {}, {id(sys.modules)}
    for name, module in list(sys.modules.items()):
        if not _is(module, types.ModuleType):
            continue
        for attribute, thing in list(vars(module).items()):
            if _is(thing, _LISTS) and attribute not in ("__builtins__", "__annotations__") and id(thing) not in seen and _entries(thing):
                seen.add(id(thing))
                found[name, attribute] = thing
    return found


def _named_list(name: str, attribute: str) -> str:
    """Whose list it is. Of a library only the library is said, of a person's plugin nothing."""

    module = sys.modules.get(name)
    file = getattr(module, "__file__", None) or ""
    if ours := named_module(file, vars(module) if module else {}):
        return f"{ours}.{attribute}"
    top = name.partition(".")[0]
    return top if "site-packages" in file or top in sys.stdlib_module_names else "other"


def _largest(rows: list[list[Any]]) -> list[list[Any]]:
    """Rows of the same name added up, the largest first."""

    added: dict[str, list[Any]] = {}
    for name, *numbers in rows:
        there = added.setdefault(name, [name, *([0] * len(numbers))])
        for place, number in enumerate(numbers, 1):
            there[place] += number
    return sorted((row for row in added.values() if row[-1] >= _SMALL), key=lambda row: -row[-1])[:KEPT_LISTS]


def what_is_kept() -> dict[str, Any]:
    """``{private, memory, libraries, counts, code, packages, copies, lists, agents, looked_ms}``. It takes seconds of computing, a million objects,
    in which others work on: for a page that is open, never while something is measured."""

    began, found = time.monotonic(), _built()
    built = found or []
    private, memory, with_c = _private(), _memory(), _in_use_of_the_c_library()
    weighing, code = _Weighing(built, 20.0), collections.Counter()
    copies, rows = _copies(weighing, code), []
    # What agents share hangs on modules: those come first, so that the first agent does not carry it.
    for key, thing in _lists().items():
        weight = weighing.weigh(thing)
        if weight >= _SMALL:
            rows.append([_named_list(*key), _entries(thing), weight])
        elif (module := sys.modules.get(key[0])) is not None:
            code[_whose(module)] += weight
    for module in list(sys.modules.values()):
        if _is(module, types.ModuleType):
            code[_whose(module)] += weighing.module(module)
    names, table = _python_names()
    rows.append(["sys.intern", names, table])
    lists, agents = _largest(rows), _by_agent(built, weighing)
    owners: collections.Counter[str] = collections.Counter()
    for (_, owner), weight in code.items():
        owners[owner] += weight
    return {"private": private, "memory": memory,
            # MUTATION: leave the large objects in and test_what_a_library_keeps_for_itself_is_told_from_objects finds them there.
            "libraries": None if with_c is None else max(0, with_c - weighing.large - table), "counts": _counts(found), "code": dict(owners),
            "packages": [[*whose, weight] for whose, weight in code.most_common() if weight >= _SMALL], "copies": copies,
            "lists": [{"name": name, "entries": entries, "estimated": weight} for name, entries, weight in lists],
            "agents": agents, "looked_ms": round((time.monotonic() - began) * 1000)}


#: A recording's stop is waited for, and what it says is said once: what is not weighed by then has no weight.
WEIGHED_WITHIN_S = 2.0


class Growth:
    """What there is at a recording's start, and at its stop what came. Only that is weighed, and neither look falls into
    what is recorded."""

    def __init__(self) -> None:
        began, found = time.monotonic(), _built()
        built = found or []
        self._private, self._memory, self._counts = _private(), _memory(), _counts(found)
        self._modules = {id(module) for module in list(sys.modules.values())}
        self._lists = {key: _entries(thing) for key, thing in _lists().items()}
        self._messages = {id(agent): _messages(agent) for _, agent in built}
        self._looked_ms = round((time.monotonic() - began) * 1000)

    def said(self) -> dict[str, Any]:
        """``{private: [then, now], memory: {part: [then, now]}, kinds: {kind: [then, now, estimated]}, lists: [[name, then, now, estimated]], looked_ms}``."""

        began, found, private, memory = time.monotonic(), _built(), _private(), _memory()
        built = found or []
        weighing = _Weighing(built, 1.0)

        def weighed(each: Iterable[Callable[[], int]]) -> int | None:
            weight = 0
            for one in each:
                # MUTATION: weigh on and test_a_stop_does_not_weigh_for_ever finds a weight.
                if time.monotonic() - began > WEIGHED_WITHIN_S:
                    return None
                weight += one()
            return weight

        now = _counts(found)
        kinds: dict[str, list[int | None]] = {kind: [self._counts[kind], now[kind], None] for kind in now}
        came = [module for module in list(sys.modules.values())
                if _is(module, types.ModuleType) and id(module) not in self._modules]
        kinds["modules"] = [len(self._modules), len(self._modules) + len(came), weighed(partial(weighing.module, module) for module in came)]
        # A chat's messages come at its end.
        # MUTATION: weigh all of them and test_a_recording_says_what_grew finds more than what came.
        kinds["messages"][2] = sum(weighing.weigh(*list(getattr(agent, "_session_messages", None) or ())[self._messages.get(id(agent), 0):])
                                   for _, agent in built)
        lists = []
        for key, thing in _lists().items():
            then, entries = self._lists.get(key, 0), _entries(thing)
            if entries > then and (weight := weighed([partial(weighing.weigh, thing)])):
                lists.append([_named_list(*key), then, entries, weight * (entries - then) // entries])
        kinds["built"][2] = sum(weighing.weigh(*list(vars(agent).values())) for _, agent in built if id(agent) not in self._messages)
        return {"private": [self._private, private],
                "memory": {part: [self._memory[part], now] for part, now in memory.items()} if self._memory and memory else None, "kinds": kinds, "lists": _largest(lists),
                "looked_ms": [self._looked_ms, round((time.monotonic() - began) * 1000)]}
