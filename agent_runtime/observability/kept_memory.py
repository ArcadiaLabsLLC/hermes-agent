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
import weakref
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
_AT_WORK = (types.GeneratorType, types.CoroutineType, types.AsyncGeneratorType)
#: Python's mark of a class whose things have their parts in the same piece of memory, and what each class has beside what
#: it says of its size: the names of those parts, and its place in the list of its parent.
_KEEPS_ITS_PARTS_WITH_IT, _BESIDE_A_CLASS = 1 << 2, 264
#: Weighed elsewhere, or only a place in a function that is weighed.
_LEFT = (types.ModuleType, type, types.FrameType)
_NOT_ITS_OWN = (types.ModuleType, type, threading.Thread, types.FrameType, *_AT_WORK)
#: The modules that make an agent, the gateway and the plugins of a home. What of theirs is looked for is known by its form,
#: whatever it is called: an update that changes more than a name costs a label, and the memory stays counted.
AGENTS, GATEWAY, PLUGINS = "run_agent", "gateway.run", "hermes_cli.plugins"


def _made_by(module: str) -> tuple[type, ...]:
    """The classes *module* makes itself."""

    return tuple(thing for thing in list(vars(sys.modules[module]).values()) if _is(thing, type) and _home_of(thing) == module
                 ) if module in sys.modules else ()


def _home_of(kind: type) -> str:
    """The module a class says it is of; asked past a class that answers for its classes."""

    try:
        return str(type.__getattribute__(kind, "__module__"))
    except AttributeError:
        return ""


def _classes() -> Iterable[type]:
    """Every class there is, also those no module holds by a name: made in a function, or within another class."""

    todo, seen = [object], set[int]()
    while todo:
        kind = todo.pop()
        if id(kind) not in seen:  # some warn when they are asked for more
            seen.add(id(kind))
            todo += type.__subclasses__(kind)
            yield kind


def _is(thing: Any, kinds: Any) -> bool:
    # MUTATION: ask isinstance and test_a_look_loads_nothing finds a module more.
    return issubclass(type(thing), kinds)


def _room(thing: Any) -> tuple[int, int]:
    """What *thing* takes in memory, and how much of it lies with the C library: Python keeps what is up to 512 bytes itself.
    Both hand out 16 bytes at a time. What a list, a set or a dictionary holds lies apart from it."""

    try:
        size = sys.getsizeof(thing, 0)
    except Exception:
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

    def room(self, code: types.CodeType) -> tuple[int, list[str]]:
        """What the list takes, and the names."""

        if code.co_filename is not self._file:
            self._file, self._there = code.co_filename, set()
        names = []
        try:
            while True:
                names.append(code._varname_from_oparg(len(names)))
        except (IndexError, AttributeError):  # the last was there, or an update took the question away
            pass
        if not names:
            return 0, names
        room, listed = (len(names) + 48) & ~15, tuple(names)
        # MUTATION: count each list and test_the_names_in_code_are_weighed finds one list four times.
        if listed not in self._there:
            self._there.add(listed)
            room += _room(listed)[0]
        return room, names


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
        #: Agents, threads and functions at work that something led to: each is weighed by itself, as somebody's own.
        self.apart: list[Any] = []
        #: Of all that was weighed, what lies with the C library.
        self.large = 0
        for _, agent in built:
            self.seen.add(agent)
        self._stop = (*_NOT_ITS_OWN, *_made_by(AGENTS), *(type(gateway) for gateway in _gateways()))

    def weigh(self, *things: Any) -> int:
        weight, todo, new = 0, list(things), self.seen.add
        while todo:
            thing = todo.pop()
            kind = type(thing)
            text = kind is str or kind is bytes  # four of ten objects, and nothing hangs on one
            if not text and _is(thing, self._stop):
                if not _is(thing, _LEFT) and new(thing):
                    self.apart.append(thing)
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
                todo.extend(there := gc.get_referents(thing))
                if kind.__flags__ & _KEEPS_ITS_PARTS_WITH_IT:
                    # MUTATION: leave it out and test_what_python_does_not_say_of_sizes_is_weighed is a third short.
                    weight += (len(there) + 8 & ~7) + 8 * (len(there) + 1) + 15 & ~15
                if _is(thing, dict):
                    # Python's tidying up does not follow a dictionary's words either.
                    todo.extend(dict.keys(thing))
            if kind is types.CodeType:
                # Python's tidying up does not follow a function's code, so it is not among them: 30 MB and more.
                # MUTATION: leave it out and test_a_functions_code_is_weighed_with_it finds next to nothing.
                room, names = self._names.room(thing)
                weight += room
                todo += names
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
        weight += self.weigh(*names)
        for thing in list(names.values()):
            if _is(thing, (type, types.FunctionType)) and getattr(thing, "__module__", None) != module.__name__:
                continue
            weight += self.weigh(thing)
            if _is(thing, type):
                weight += self.kind(thing)
        return weight

    def kind(self, kind: type) -> int:
        """A class with all that is its own."""

        if not self.seen.add(kind):
            return 0
        room, large = _room(kind)
        self.large += large
        return room + _BESIDE_A_CLASS + self.weigh(*gc.get_referents(kind), *type.__getattribute__(kind, "__dict__"))


def _private() -> int | None:
    """What this process alone holds, in bytes: what it would give back if it ended."""

    try:
        if sys.platform == "linux":
            lines = Path("/proc/self/smaps_rollup").read_text(encoding="ascii").splitlines()
            return sum(int(line.split()[1]) * 1024 for line in lines if line.startswith(("Private_Clean:", "Private_Dirty:")))
        import psutil

        return int(psutil.Process().memory_full_info().uss)
    except Exception:
        return None


def _memory() -> dict[str, int] | None:
    """All of this process that is in memory, in bytes and in parts that add up; None where the system does not say.

    ``objects``: in use by Python and by libraries. ``threads``: their stacks. ``free``: given back by the program and kept by
    the two that hand memory out; what of that is in memory is not said, so it is never more than what the others leave.
    ``files_shared``: of program and library files, what another process has open too; ``files_here``: what none has. That
    other process may end, and a part goes from the one to the other without anything having grown. Elsewhere than on Linux
    and Windows only what it shares is told from what it does not."""

    if sys.platform == "win32":
        from agent_runtime.observability import windows_memory

        try:
            own, threads, here, shared = windows_memory.shares()
        except (OSError, AttributeError):
            return None
        return {**_parts_of_its_own(own, threads), "files_here": here, "files_shared": shared}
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
        threads = _stacks()
    except (OSError, KeyError, ValueError, AttributeError):
        return None
    return {**_parts_of_its_own(own, threads), "files_here": here, "files_shared": files - here}


def _parts_of_its_own(own: int, threads: int) -> dict[str, int]:
    """Of *own*, no file's. What is not in use or free as far as it is said has no name."""

    in_use = free = 0
    # MUTATION: let one that does not say end the look and test_one_that_does_not_say_takes_no_other_name_away has no parts.
    for asked in (_pythons_own, _the_c_librarys):
        try:
            used, kept = asked()
        except (OSError, ValueError, AttributeError):
            continue
        in_use, free = in_use + used, free + kept
    threads = min(threads, own)
    objects = min(in_use, own - threads)
    rest = own - threads - objects
    return {"objects": objects, "threads": threads, "free": min(free, rest), "not_named": max(0, rest - free)}


def _pythons_own() -> tuple[int, int]:
    """In use and free of what Python keeps for objects of up to 512 bytes: it says so itself, into a file."""

    said = _what_python_writes(ctypes.pythonapi._PyObject_DebugMallocStats)
    arenas, used = (int(found[1].replace(",", "")) for found in (
        re.search(r"bytes/arena += +([\d,]+)", said), re.search(r"bytes in allocated blocks += +([\d,]+)", said)) if found)
    return used, arenas - used


def _what_python_writes(write: Callable[[Any], Any]) -> str:
    if sys.platform == "win32":
        from agent_runtime.observability.windows_memory import what_python_writes

        return what_python_writes(write)
    libc, text, size = ctypes.CDLL(None), ctypes.c_char_p(), ctypes.c_size_t()
    libc.open_memstream.restype = ctypes.c_void_p
    file = ctypes.c_void_p(libc.open_memstream(ctypes.byref(text), ctypes.byref(size)))
    try:
        write(file)
    finally:
        libc.fclose(file)
    said = ctypes.string_at(text, size.value).decode("ascii", "replace")
    libc.free(text)
    return said


def _the_c_librarys() -> tuple[int, int]:
    """The same of everything larger and of what libraries ask for themselves."""

    if sys.platform == "win32":
        from agent_runtime.observability.windows_memory import heaps

        return heaps()

    class Said(ctypes.Structure):
        _fields_ = [(name, ctypes.c_size_t) for name in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks",
                                                         "uordblks", "fordblks", "keepcost")]

    ask = ctypes.CDLL(None).mallinfo2
    ask.restype = Said
    said = ask()
    return said.uordblks + said.hblkhd, said.fordblks


def _in_use_of_the_c_library() -> int | None:
    try:
        return _the_c_librarys()[0] if sys.platform in ("linux", "win32") else None
    except (OSError, AttributeError):  # a C library that does not say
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


def _own(thing: Any) -> dict[str, Any]:
    """The parts of *thing*, past a class that answers for them."""

    try:
        return object.__getattribute__(thing, "__dict__")
    except AttributeError:
        return {}


def _gateways() -> list[Any]:
    """The gateway at work: what its module holds without keeping it alive."""

    kinds = _made_by(GATEWAY)
    held = [value() for value in list(vars(sys.modules[GATEWAY]).values()) if type(value) is weakref.ref] if kinds else []
    return [thing for thing in held if _is(thing, kinds)]


def _numbered(agents: Iterable[Any], numbers: dict[Any, int]) -> list[tuple[int, Any]]:
    """Each agent with its person's number: those of one home share it."""

    found = []
    for agent in agents:
        scopes = (_own(part).get("scope") for part in list(_own(agent).values()))
        home = next((key for scope in scopes if (key := _own(scope).get("hermes_home_key"))), None)
        found.append((numbers.setdefault(home, len(numbers) + 1), agent))
    return found


def _built(numbers: dict[Any, int] | None = None) -> list[tuple[int, Any]]:
    """The agents that the gateway keeps for chats, in whichever of its dictionaries: alone or first of what is kept with them."""

    kinds, found = _made_by(AGENTS), {}
    for kept in (part for gateway in _gateways() for part in list(_own(gateway).values()) if kinds and _is(part, dict)):
        for entry in list(dict.values(kept)):
            agent = entry[0] if type(entry) is tuple and entry else entry
            if _is(agent, kinds):
                found[id(agent)] = agent
    return _numbered(found.values(), {} if numbers is None else numbers)


def _form(part: Any) -> str | None:
    """What a part of an agent is, by what is in it: the first entry is enough."""

    if type(part) is str:
        return "prompts" if len(part) > 1000 else None
    first = list.__getitem__(part, 0) if _is(part, list) and _entries(part) else None
    if not _is(first, dict):
        return None
    # MUTATION: ask for another word and test_an_agents_parts_are_known_whatever_they_are_called finds them without their kind.
    return "messages" if "role" in first else "tools" if "function" in first or "input_schema" in first else None


def _messages(agent: Any) -> list[Any]:
    """The longest: a part of them can stand in a list of its own."""

    return max((part for part in list(_own(agent).values()) if _form(part) == "messages"), key=_entries, default=[])


def _agents_of_homes() -> int | None:
    """How many homes have their plugins here: a dictionary of the one kind of thing that the plugins' module makes for them."""

    kinds = _made_by(PLUGINS)
    held = [thing for thing in list(vars(sys.modules[PLUGINS]).values())] if PLUGINS in sys.modules else []
    for thing in held:
        if _is(thing, dict) and _entries(thing) and all(_is(each, kinds) for each in list(dict.values(thing))):
            return _entries(thing)
    # MUTATION: count none and plugins that are kept another way read as a program without agents.
    return None if any(_is(thing, kinds) for thing in held) else 0


def _counts(built: list[tuple[int, Any]]) -> dict[str, int | None]:
    return {"agents": _agents_of_homes(), "built": len(built), "messages": sum(len(_messages(agent)) for _, agent in built),
            "threads": threading.active_count(), "store_files": _store_files()}


def _by_agent(built: list[tuple[int, Any]], weighing: _Weighing, rows: dict[int, dict[str, Any]]) -> None:
    for number, agent in built:
        row = rows.setdefault(number, {"agent": number, "built": 0, "messages": 0, "estimated": collections.Counter(rest=0)})
        row["built"] += 1
        row["messages"] += len(_messages(agent))
        for name, part, form in sorted(((name, part, _form(part)) for name, part in list(_own(agent).items())), key=lambda each: each[2] is None):
            weight = weighing.weigh(part)
            # MUTATION: call every other part the rest and test_a_part_nobody_named_goes_by_its_own_name does not find it.
            row["estimated"][form or (name if weight >= _SMALL else "rest")] += weight


def _whose(module: types.ModuleType) -> tuple[str, str]:
    file = vars(module).get("__file__")
    return package_and_owner(vars(module).get("__name__", ""), file if isinstance(file, str) else "")


def _whose_name(name: str) -> tuple[str, str]:
    module = sys.modules.get(name)
    return _whose(module) if _is(module, types.ModuleType) else package_and_owner(name, "")


def _function_of(thing: Any) -> str:
    """The module of what a thread or a waiting function is at work on."""

    if _is(thing, threading.Thread):
        return _home_of(type(thing))
    frame = next((frame for part in ("gi_frame", "cr_frame", "ag_frame") if (frame := getattr(thing, part, None)) is not None), None)
    return str(frame.f_globals.get("__name__", "")) if frame is not None else ""


def _at_work(weighing: _Weighing) -> Iterable[tuple[tuple[str, str], list[Any]]]:
    """What the gateway has, and what each function that runs on a thread just now holds: no module leads to either."""

    for gateway in _gateways():
        if weighing.seen.add(gateway):
            yield _whose_name(_home_of(type(gateway))), [_own(gateway)]
    for frame in list(sys._current_frames().values()):
        while frame is not None:
            if frame.f_code.co_filename != __file__:
                yield _whose_name(str(frame.f_globals.get("__name__", ""))), list(frame.f_locals.values())
            frame = frame.f_back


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

    began, numbers = time.monotonic(), {}
    built = _built(numbers)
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
    for kind in _classes():
        code[_whose_name(_home_of(kind))] += weighing.kind(kind)
    agents: dict[int, dict[str, Any]] = {}
    _by_agent(built, weighing, agents)
    for whose, things in _at_work(weighing):
        code[whose] += weighing.weigh(*things)
    while weighing.apart:
        thing = weighing.apart.pop()
        if _is(thing, _made_by(AGENTS)):  # one that no chat of the gateway's keeps
            built += (one := _numbered([thing], numbers))
            _by_agent(one, weighing, agents)
        else:
            code[_whose_name(_function_of(thing))] += weighing.weigh(*gc.get_referents(thing))
    names, table = _python_names()
    rows.append(["sys.intern", names, table])
    lists = _largest(rows)
    owners: collections.Counter[str] = collections.Counter()
    for (_, owner), weight in code.items():
        owners[owner] += weight
    return {"private": private, "memory": memory,
            # MUTATION: leave the large objects in and test_what_a_library_keeps_for_itself_is_told_from_objects finds them there.
            "libraries": None if with_c is None else max(0, with_c - weighing.large - table), "counts": _counts(built), "code": dict(owners),
            "packages": [[*whose, weight] for whose, weight in code.most_common() if weight >= _SMALL], "copies": copies,
            "lists": [{"name": name, "entries": entries, "estimated": weight} for name, entries, weight in lists],
            "agents": [{**row, "estimated": dict(row["estimated"])} for row in agents.values()], "looked_ms": round((time.monotonic() - began) * 1000)}


#: A recording's stop is waited for, and what it says is said once: what is not weighed by then has no weight.
WEIGHED_WITHIN_S = 2.0


class Growth:
    """What there is at a recording's start, and at its stop what came. Only that is weighed, and neither look falls into
    what is recorded."""

    def __init__(self) -> None:
        began, built = time.monotonic(), _built()
        self._private, self._memory, self._counts = _private(), _memory(), _counts(built)
        self._modules = {id(module) for module in list(sys.modules.values())}
        self._lists = {key: _entries(thing) for key, thing in _lists().items()}
        self._messages = {id(agent): len(_messages(agent)) for _, agent in built}
        self._looked_ms = round((time.monotonic() - began) * 1000)

    def said(self) -> dict[str, Any]:
        """``{private: [then, now], memory: {part: [then, now]}, kinds: {kind: [then, now, estimated]}, lists: [[name, then, now, estimated]], looked_ms}``."""

        began, built, private, memory = time.monotonic(), _built(), _private(), _memory()
        weighing = _Weighing(built, 1.0)

        def weighed(each: Iterable[Callable[[], int]]) -> int | None:
            weight = 0
            for one in each:
                # MUTATION: weigh on and test_a_stop_does_not_weigh_for_ever finds a weight.
                if time.monotonic() - began > WEIGHED_WITHIN_S:
                    return None
                weight += one()
            return weight

        now = _counts(built)
        kinds: dict[str, list[int | None]] = {kind: [self._counts[kind], now[kind], None] for kind in now}
        came = [module for module in list(sys.modules.values())
                if _is(module, types.ModuleType) and id(module) not in self._modules]
        kinds["modules"] = [len(self._modules), len(self._modules) + len(came), weighed(partial(weighing.module, module) for module in came)]
        # A chat's messages come at its end.
        # MUTATION: weigh all of them and test_a_recording_says_what_grew finds more than what came.
        kinds["messages"][2] = sum(weighing.weigh(*_messages(agent)[self._messages.get(id(agent), 0):])
                                   for _, agent in built)
        lists = []
        for key, thing in _lists().items():
            then, entries = self._lists.get(key, 0), _entries(thing)
            if entries > then and (weight := weighed([partial(weighing.weigh, thing)])):
                lists.append([_named_list(*key), then, entries, weight * (entries - then) // entries])
        kinds["built"][2] = sum(weighing.weigh(*list(_own(agent).values())) for _, agent in built if id(agent) not in self._messages)
        return {"private": [self._private, private],
                "memory": {part: [self._memory[part], now] for part, now in memory.items()} if self._memory and memory else None, "kinds": kinds, "lists": _largest(lists),
                "looked_ms": [self._looked_ms, round((time.monotonic() - began) * 1000)]}
