"""What this process keeps in memory, by kind: read when the page asks, and as the growth between a recording's ends.

Counts and ``private`` are exact. ``estimated`` is the sum of ``sys.getsizeof`` over what hangs on a thing, each object
counted once and with the first that leads to it; no stack, no library's own memory (a database's page cache) is in it.
What ``private`` has beyond the estimates is not named. Agents are numbers in the order they came. Nothing is imported
for it: a module that is not loaded keeps nothing.
"""

from __future__ import annotations

import collections
import gc
import os
import sys
import threading
import time
import types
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
_KINDS_OF_AN_AGENT = {"_session_messages": "messages", "tools": "tools", "_cached_system_prompt": "prompts",
                      "_cached_system_prompt_static": "prompts"}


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
        self.seen = _Seen()
        for _, agent in built:
            self.seen.add(agent)
        # An agent and the gateway are weighed by themselves, whatever leads to them.
        self._stop = (*_NOT_ITS_OWN, *(kind for module, name in (("run_agent", "AIAgent"), ("gateway.run", "GatewayRunner"))
                                       if isinstance(kind := getattr(sys.modules.get(module), name, None), type)))

    def weigh(self, *things: Any) -> int:
        weight, todo, new = 0, list(things), self.seen.add
        while todo:
            thing = todo.pop()
            if isinstance(thing, self._stop):
                continue
            # A module's own names belong to the module, not to each function of it.
            if type(thing) is dict and "__name__" in thing and "__builtins__" in thing:
                continue
            if not new(thing):
                continue
            try:
                weight += sys.getsizeof(thing, 0)
            except Exception:  # noqa: BLE001 - an object that cannot say weighs nothing
                pass
            todo.extend(gc.get_referents(thing))
            self._weighed += 1
            if self._weighed % _GivesWay.AT_ONCE == 0:
                self._give_way()
        return weight

    def module(self, module: types.ModuleType) -> int:
        """What the module defines itself: a class or function it only imported is its maker's."""

        weight = 0
        for thing in list(vars(module).values()):
            if isinstance(thing, (type, types.FunctionType)) and getattr(thing, "__module__", None) != module.__name__:
                continue
            weight += self.weigh(thing)
            if isinstance(thing, type):
                weight += sys.getsizeof(thing, 0) + self.weigh(*list(vars(thing).values()))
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


def _built() -> list[tuple[int, Any]]:
    """Each agent built for a chat, with its person's number: those of one home share it."""

    runner = getattr(sys.modules.get("gateway.run"), "_gateway_runner_ref", lambda: None)()
    numbers: dict[Any, int] = {}
    found = []
    for entry in list(getattr(runner, "_agent_cache", {}).values()):
        agent = entry[0] if isinstance(entry, tuple) and entry else entry
        if hasattr(agent, "_session_messages") or hasattr(agent, "_cached_system_prompt"):
            home = getattr(getattr(getattr(agent, "_session_db", None), "scope", None), "hermes_home_key", None)
            found.append((numbers.setdefault(home, len(numbers) + 1), agent))
    return found


def _messages(agent: Any) -> int:
    return len(getattr(agent, "_session_messages", None) or ())


def _counts(built: list[tuple[int, Any]]) -> dict[str, int | None]:
    return {"agents": len(getattr(sys.modules.get("hermes_cli.plugins"), "_plugin_managers_by_home", ())), "built": len(built),
            "messages": sum(_messages(agent) for _, agent in built), "threads": threading.active_count(),
            "store_files": _store_files()}


def _by_agent(built: list[tuple[int, Any]], weighing: _Weighing) -> list[dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for number, agent in built:
        row = rows.setdefault(number, {"agent": number, "built": 0, "messages": 0,
                                       "estimated": dict.fromkeys(("messages", "tools", "prompts", "rest"), 0)})
        row["built"] += 1
        row["messages"] += _messages(agent)
        own = dict(vars(agent))
        for name, kind in _KINDS_OF_AN_AGENT.items():
            row["estimated"][kind] += weighing.weigh(own.pop(name, None))
        row["estimated"]["rest"] += weighing.weigh(*own.values())
    return list(rows.values())


def _owner(module: types.ModuleType) -> str:
    file = getattr(module, "__file__", None)
    return package_and_owner(getattr(module, "__name__", ""), file if isinstance(file, str) else "")[1]


def _copies(weighing: _Weighing, code: collections.Counter[str]) -> list[dict[str, Any]]:
    """Files loaded as more than one module. One copy beside the first is weighed and stands for the others; the first is
    *code* like any other."""

    by_file: dict[str, dict[int, types.ModuleType]] = {}
    for module in list(sys.modules.values()):
        if isinstance(module, types.ModuleType) and isinstance(file := getattr(module, "__file__", None), str):
            by_file.setdefault(file, {})[id(module)] = module
    rows: dict[str, dict[str, Any]] = {}
    for file, same in by_file.items():
        if len(same) < 2:
            continue
        first, second, *_ = same.values()
        code[_owner(first)] += weighing.module(first)
        name = plugin_kind(file) or named_module(file, vars(first)) or "other"
        row = rows.setdefault(name, {"name": name, "files": 0, "copies": 0, "extra": 0, "estimated": 0})
        row["files"] += 1
        row["copies"] = max(row["copies"], len(same))
        row["extra"] += len(same) - 1
        row["estimated"] += weighing.module(second) * (len(same) - 1)
    return sorted(rows.values(), key=lambda row: -row["estimated"])


def _lists() -> dict[tuple[str, str], Any]:
    """Every list a module holds, by module and name."""

    found, seen = {}, {id(sys.modules)}
    for name, module in list(sys.modules.items()):
        if not isinstance(module, types.ModuleType):
            continue
        for attribute, thing in list(vars(module).items()):
            if isinstance(thing, _LISTS) and thing and attribute not in ("__builtins__", "__annotations__") and id(thing) not in seen:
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
    """``{private, counts, code, copies, lists, agents, looked_ms}``. It takes seconds of computing, a million objects,
    in which others work on: for a page that is open, never while something is measured."""

    began, built = time.monotonic(), _built()
    private, weighing, code = _private(), _Weighing(built, 20.0), collections.Counter()
    copies, rows = _copies(weighing, code), []
    # What agents share hangs on modules: those come first, so that the first agent does not carry it.
    for key, thing in _lists().items():
        weight = weighing.weigh(thing)
        if weight >= _SMALL:
            rows.append([_named_list(*key), len(thing), weight])
        elif (module := sys.modules.get(key[0])) is not None:
            code[_owner(module)] += weight
    for module in list(sys.modules.values()):
        if isinstance(module, types.ModuleType):
            code[_owner(module)] += weighing.module(module)
    lists = _largest(rows)
    return {"private": private, "counts": _counts(built), "code": dict(code), "copies": copies,
            "lists": [{"name": name, "entries": entries, "estimated": weight} for name, entries, weight in lists],
            "agents": _by_agent(built, weighing), "looked_ms": round((time.monotonic() - began) * 1000)}


class Growth:
    """What there is at a recording's start, and at its stop what came. Only that is weighed, and neither look falls into
    what is recorded."""

    def __init__(self) -> None:
        began, built = time.monotonic(), _built()
        self._private, self._counts = _private(), _counts(built)
        self._modules = {id(module) for module in list(sys.modules.values())}
        self._lists = {key: len(thing) for key, thing in _lists().items()}
        self._messages = {id(agent): _messages(agent) for _, agent in built}
        self._looked_ms = round((time.monotonic() - began) * 1000)

    def said(self) -> dict[str, Any]:
        """``{private: [then, now], kinds: {kind: [then, now, estimated]}, lists: [[name, then, now, estimated]], looked_ms}``."""

        began, built, private = time.monotonic(), _built(), _private()
        weighing = _Weighing(built, 2.0)
        now = _counts(built)
        kinds: dict[str, list[int | None]] = {kind: [self._counts[kind], now[kind], None] for kind in now}
        came = [module for module in list(sys.modules.values())
                if isinstance(module, types.ModuleType) and id(module) not in self._modules]
        kinds["modules"] = [len(self._modules), len(self._modules) + len(came), sum(weighing.module(module) for module in came)]
        # A chat's messages come at its end.
        # MUTATION: weigh all of them and test_a_recording_says_what_grew finds more than what came.
        kinds["messages"][2] = sum(weighing.weigh(*list(getattr(agent, "_session_messages", None) or ())[self._messages.get(id(agent), 0):])
                                   for _, agent in built)
        lists = []
        for key, thing in _lists().items():
            then, entries = self._lists.get(key, 0), len(thing)
            if entries > then and (weight := weighing.weigh(thing)):
                lists.append([_named_list(*key), then, entries, weight * (entries - then) // entries])
        kinds["built"][2] = sum(weighing.weigh(*list(vars(agent).values())) for _, agent in built if id(agent) not in self._messages)
        return {"private": [self._private, private], "kinds": kinds, "lists": _largest(lists),
                "looked_ms": [self._looked_ms, round((time.monotonic() - began) * 1000)]}
