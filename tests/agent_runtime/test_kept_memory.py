"""What Insights says of memory: counts, estimates by kind, and what grew over a recording. No name of a home or a person in it."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import threading
import time
import types
import weakref
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.observability import kept_memory, loaded_code
from agent_runtime.observability.kept_memory import Growth, what_is_kept
from agent_runtime.observability.work_record import record_work

MB = 1 << 20


class _Agent:
    def __init__(self, home, messages):
        self._session_db = SimpleNamespace(scope=SimpleNamespace(hermes_home_key=f"/home/somebody/{home}"))
        self._session_messages = [{"role": "user", "content": f"{home} {number} " + "x" * 50_000} for number in range(messages)]
        self.tools = [{"type": "function", "function": {"name": f"{home} a tool"}}]
        self._cached_system_prompt = f"{home} " + "p" * 30_000


class _Gateway:
    def __init__(self, cache):
        self._agent_cache = cache


def _program(monkeypatch, gateway):
    for kind, module, name in ((_Agent, "run_agent", "AIAgent"), (_Gateway, "gateway.run", "GatewayRunner")):
        monkeypatch.setattr(kind, "__module__", module)
        made = types.ModuleType(module)
        setattr(made, name, kind)
        monkeypatch.setitem(sys.modules, module, made)
    made._gateway_runner_ref = weakref.ref(gateway)


@pytest.fixture
def agents(monkeypatch):
    gateway = _Gateway({"a": (_Agent("anna", 4), "sig"), "b": (_Agent("bert", 2), "sig"), "c": (_Agent("anna", 1), "sig"), "d": (object(), "sig")})
    _program(monkeypatch, gateway)
    yield gateway._agent_cache


def _module(monkeypatch, name, file, **names):
    module = types.ModuleType(name)
    module.__file__ = file
    vars(module).update(names)
    monkeypatch.setitem(sys.modules, name, module)


def test_each_agent_is_a_number_with_what_is_kept_for_it(agents):
    said = what_is_kept()
    first, second = said["agents"]
    assert (first["agent"], first["built"], first["messages"]) == (1, 2, 5) and (second["agent"], second["built"], second["messages"]) == (2, 1, 2)
    assert 5 * 50_000 < first["estimated"]["messages"] < 5 * 52_000 and 60_000 < first["estimated"]["prompts"] < 61_000
    assert said["counts"]["messages"] == 7 and said["counts"]["built"] == 3 and said["counts"]["threads"] > 0
    assert any(row[1] == "python" for row in said["packages"]) and sum(row[2] for row in said["packages"]) < sum(said["code"].values())
    assert said["private"] > 10 * MB and said["code"]["python"] > MB and said["code"]["ours"] > 0
    # MUTATION: give the home instead of its number and a name of somebody is in the answer.
    assert not [word for word in ("anna", "bert", "somebody", "/", "a tool") if word in json.dumps(said).replace("plugins/", "")]


def _renamed(thing, old, new):
    setattr(thing, new, getattr(thing, old))
    delattr(thing, old)


def test_an_update_that_renames_everything_takes_no_name_away(monkeypatch):
    gateway = _Gateway({"a": (_Agent("anna", 4), "sig"), "b": (_Agent("bert", 2), "sig")})
    _program(monkeypatch, gateway)
    before = what_is_kept()
    for thing, old in ((gateway, "_agent_cache"), (sys.modules["gateway.run"], "_gateway_runner_ref"), (sys.modules["gateway.run"], "GatewayRunner"),
                       (sys.modules["run_agent"], "AIAgent"), *((entry[0], name) for entry in gateway._agent_cache.values() for name in (
                           "_session_messages", "tools", "_cached_system_prompt", "_session_db"))):
        _renamed(thing, old, f"_what_an_update_calls{old}")
    after = what_is_kept()
    assert after["counts"]["built"] == 2 and after["counts"]["messages"] == 6
    for was, now in zip(before["agents"], after["agents"], strict=True):
        assert was["estimated"].keys() == now["estimated"].keys()
        assert all(abs(now["estimated"][kind] - weight) < 500 for kind, weight in was["estimated"].items())


def test_an_agent_that_is_kept_elsewhere_is_found_by_the_look(agents, monkeypatch):
    from agent_runtime.observability import work_looks

    monkeypatch.setattr(work_looks, "_SOMEWHERE_ELSE", [agents.pop("b")[0]], raising=False)
    said = what_is_kept()
    # MUTATION: leave what something led to where it is and its messages have no name.
    assert said["counts"]["built"] == 3 and said["counts"]["messages"] == 7 and 2 * 50_000 < said["agents"][1]["estimated"]["messages"] < 2 * 52_000


def test_a_part_of_another_form_stays_counted_under_its_own_name(agents):
    for entry in list(agents.values())[:3]:
        entry[0]._session_messages = tuple(text["content"] for text in entry[0]._session_messages)
    said = what_is_kept()
    assert said["counts"]["messages"] == 0 and 4 * 50_000 < said["agents"][0]["estimated"]["_session_messages"] < 5 * 52_000


def test_a_part_nobody_named_goes_by_its_own_name(agents):
    agents["a"][0]._what_an_update_calls_it = ["m" * 200_000]
    first, _ = what_is_kept()["agents"]
    assert 200_000 < first["estimated"]["_what_an_update_calls_it"] < 201_000


def test_homes_are_counted_by_what_is_kept_for_them(monkeypatch):
    class _Plugins:
        __module__ = "hermes_cli.plugins"

    plugins = types.ModuleType("hermes_cli.plugins")
    plugins.PluginManager = _Plugins
    monkeypatch.setitem(sys.modules, "hermes_cli.plugins", plugins)
    assert kept_memory._agents_of_homes() == 0
    plugins._whatever = {"a home": _Plugins(), "another": _Plugins()}
    assert kept_memory._agents_of_homes() == 2
    plugins._whatever = next(iter(plugins._whatever.values()))
    assert kept_memory._agents_of_homes() is None


@pytest.mark.parametrize("module", [kept_memory.AGENTS, kept_memory.GATEWAY, kept_memory.PLUGINS])
def test_the_three_modules_are_there(module):
    assert Path(loaded_code._ROOT, *module.split(".")).with_suffix(".py").is_file(), (
        f"{module} is gone: what it makes is still counted, with the rest of the engine, and Insights shows no agents apart. Name the module that "
        "makes them now in agent_runtime/observability/kept_memory.py")


def test_what_no_module_names_is_weighed_as_its_makers(monkeypatch):
    def makes():
        class Within:
            TEXT = "a class made in a function " + "w" * MB
        return Within

    Within = makes()
    Within.__module__ = "json"
    began = threading.Event(), threading.Event()

    def works():
        kept = ["what a function holds while it waits" + "k" * (2 * MB)]
        began[0].set()
        began[1].wait(20)
        return kept

    before = {name: weight for name, _, weight in what_is_kept()["packages"]}
    thread = threading.Thread(target=works)
    thread.start()
    began[0].wait(20)
    try:
        after = {name: weight for name, _, weight in what_is_kept()["packages"]}
    finally:
        began[1].set()
        thread.join(20)
    # MUTATION: ask only the modules for their classes and json weighs next to nothing.
    assert after["json"] > MB and Within
    assert 1.9 * MB < after[__name__.partition(".")[0] if __name__.partition(".")[0] in after else ".".join(__name__.split(".")[:2])] - before.get(
        ".".join(__name__.split(".")[:2]), 0) < 3 * MB


def test_a_kind_of_plugins_is_a_folder_that_holds_plugins():
    kinds = loaded_code._plugin_kinds()
    assert {"web", "platforms", "delegation"} <= kinds and not {"eternia-lens", "__pycache__"} & kinds
    for ours in loaded_code._OURS:
        assert list(Path(loaded_code._ROOT, *ours.split(".")[:-1]).glob(ours.rpartition(".")[2] + "*")), f"{ours} is no part of ours any more"


def test_code_loaded_twice_is_counted_and_weighed(monkeypatch):
    loaded_code._named.clear()
    lies = loaded_code._ROOT + os.path.join("plugins", "video_gen", "a_private_name", "__init__.py")
    for number in range(4):
        _module(monkeypatch, f"hermes_plugins.a_private_name__home_{number}", lies, _ROWS=[f"{number}" + "y" * MB])
    # It lies under the program's folder and is a person's own all the same.
    for number in range(2):
        _module(monkeypatch, f"hermes_plugins.my_notes__home_{number}", loaded_code._ROOT + os.path.join("plugins", "my-notes", "__init__.py"), _MINE=[f"{number}" + "z" * MB])
    said = what_is_kept()
    rows = {row["name"]: row for row in said["copies"]}
    row = rows["plugins/video_gen"]
    assert (row["files"], row["copies"], row["extra"]) == (1, 4, 3)
    # MUTATION: weigh the first copy for the others and it is what all of them have in common too.
    assert 3 * MB < row["estimated"] < 3.1 * MB and rows["other"]["estimated"] > MB
    text = json.dumps(said)
    assert "private_name" not in text and "__home_" not in text and "my_notes" not in text and "_MINE" not in text


def test_a_list_of_a_module_is_named_and_counted_once(monkeypatch):
    from agent_runtime.observability import work_looks

    monkeypatch.setattr(work_looks, "_A_LONG_LIST", kept := [str(number) * 100 for number in range(5000)], raising=False)
    monkeypatch.setattr(work_looks, "_THE_SAME", kept, raising=False)
    said = [row for row in what_is_kept()["lists"] if row["name"].startswith("agent_runtime.observability.work_looks")]
    assert [(row["name"].rpartition(".")[2], row["entries"]) for row in said] == [("_A_LONG_LIST", 5000)]
    assert said[0]["estimated"] > 5000 * 300


def test_a_recording_says_what_grew(agents, monkeypatch):
    from agent_runtime.observability import work_looks

    monkeypatch.setattr(work_looks, "_A_LONG_LIST", kept := ["x" * 1000 + str(number) for number in range(1000)], raising=False)
    record_work("start", "ab" * 8)
    agents["a"][0]._session_messages += [{"role": "user", "content": f"{number}" + "n" * 100_000} for number in range(10)]
    agents["d"] = (_Agent("carl", 0), "sig")
    kept += ["x" * 1000 + str(number) for number in range(1000, 2000)]
    _module(monkeypatch, "somebodys_module", "/home/somebody/m.py", TEXT="t" * MB)
    grown = record_work("stop", "ab" * 8)["grown"]
    kinds = grown["kinds"]
    assert kinds["messages"][:2] == [7, 17] and MB * 0.95 < kinds["messages"][2] < MB
    assert kinds["built"][:2] == [3, 4] and 30_000 < kinds["built"][2] < 40_000
    assert kinds["modules"][1] - kinds["modules"][0] >= 1 and kinds["modules"][2] > MB
    (line,) = [line for line in grown["lists"] if line[0].endswith("._A_LONG_LIST")]
    assert line[1:3] == [1000, 2000] and MB * 0.9 < line[3] < MB * 1.1
    assert len(grown["private"]) == len(grown["looked_ms"]) == 2 and "somebody" not in json.dumps(grown)


def test_a_stop_does_not_weigh_for_ever(agents, monkeypatch):
    growth = Growth()
    _module(monkeypatch, "a_late_one", "/somewhere/late.py", TEXT="t" * MB)
    monkeypatch.setattr(kept_memory, "WEIGHED_WITHIN_S", -1.0)
    modules = growth.said()["kinds"]["modules"]
    assert modules[1] > modules[0] and modules[2] is None


def test_what_did_not_grow_weighs_nothing(agents):
    kinds = Growth().said()["kinds"]
    assert kinds["messages"] == [7, 7, 0] and kinds["built"] == [3, 3, 0] and kinds["modules"][2] == 0


def test_what_the_system_does_not_say_is_null(monkeypatch):
    monkeypatch.setattr(kept_memory.sys, "platform", "somewhere")
    monkeypatch.setitem(sys.modules, "psutil", None)
    assert kept_memory._private() is None and kept_memory._store_files() is None


def test_a_look_loads_nothing(monkeypatch):
    """A library's stand-ins load what they stand for when they are asked for their class: openai's are 1,263 modules."""

    class _StandsIn:
        @property
        def __class__(self):
            _module(monkeypatch, "what_it_stands_for", "/somewhere/else.py")
            return dict

    class _FillsItself(dict):
        def __len__(self):
            # MUTATION: ask it how long it is and 38 files of providers come in with the first look.
            _module(monkeypatch, "what_it_is_filled_from", "/somewhere/third.py")
            return super().__len__()

    from agent_runtime.observability import work_looks

    monkeypatch.setattr(work_looks, "_FILLS_ITSELF", _FillsItself(one="w" * 200_000), raising=False)
    growth = Growth()
    monkeypatch.setattr(work_looks, "_STANDS_IN", _StandsIn(), raising=False)
    monkeypatch.setattr(work_looks, "_MANY", [_StandsIn() for _ in range(3)], raising=False)
    _module(monkeypatch, "a_new_one", "/somewhere/new.py", ONE=_StandsIn(), SOME=[_StandsIn()])
    what_is_kept()
    growth.said()  # what both need themselves is there now
    before = set(sys.modules)
    what_is_kept()
    growth.said()
    assert set(sys.modules) == before and not {"what_it_stands_for", "what_it_is_filled_from"} & before


def test_a_functions_code_is_weighed_with_it():
    names: dict = {}
    exec(f"def long():\n    return {'w' * 50_000!r}, lambda: {'v' * 50_000!r}", names)
    assert kept_memory._Weighing([], 0).weigh(names["long"]) > 100_000


def test_the_names_in_code_are_weighed():
    names = ", ".join(f"a_name_{number}" for number in range(200))
    made: dict = {}
    exec("\n".join(f"def f{at}({names}): pass" for at in range(4)), made)
    codes = [made[f"f{at}"].__code__ for at in range(4)]
    weighing = kept_memory._NamesInCode()
    rooms = [weighing.room(code) for code in codes]
    rooms = [room for room, _ in rooms]
    assert 200 * 8 < rooms[0] - 240 < 200 * 8 + 80 and rooms[1:] == [240] * 3, (
        "Python no longer says the names in a function's code (code._varname_from_oparg): about 12 MB of Hermes lose their name in Insights")


def test_pythons_table_of_names_is_weighed():
    count, table = kept_memory._python_names()
    assert count > 1000, "Python no longer says how many names it keeps (sys.getunicodeinternedsize): about 7 MB of Hermes lose their name in Insights"
    grown = {}
    for number in range(count):
        grown[str(number)] = None
    assert abs(table - sys.getsizeof(grown)) < 200


@pytest.mark.skipif(sys.platform != "linux", reason="the parts are Linux's")
def test_what_a_library_keeps_for_itself_is_told_from_objects(monkeypatch):
    from agent_runtime.observability import work_looks

    before = what_is_kept()["libraries"]
    monkeypatch.setattr(work_looks, "_LARGE", [bytes(100_000) for _ in range(200)], raising=False)
    monkeypatch.setattr(work_looks, "_SMALL_ONES", {f"{number} a text": [number] for number in range(100_000)}, raising=False)
    store = sqlite3.connect(":memory:")
    store.execute("create table t (b)")
    store.execute("insert into t values (zeroblob(20000000))")
    assert 17 * MB < what_is_kept()["libraries"] - before < 22 * MB
    store.close()


@pytest.mark.skipif(sys.platform != "linux", reason="Python is asked what is in use")
def test_small_objects_weigh_what_python_takes_for_them():
    before = kept_memory._pythons_own()[0]
    kept = [(number, f"{number} a text", b"%d bytes" % number) for number in range(10_000, 110_000)]
    took = kept_memory._pythons_own()[0] - before
    weighed = kept_memory._Weighing([], 0).weigh(kept) - sys.getsizeof(kept)
    # MUTATION: leave the rounding out and it is a tenth short.
    assert abs(weighed - took) < took * 0.02


class _HasParts:
    def __init__(self, number):
        self.one, self.two = [], number


@pytest.mark.skipif(sys.platform not in ("linux", "win32"), reason="Python is asked what is in use")
@pytest.mark.parametrize("make", [
    lambda number: _HasParts(None), lambda number: {f"{number} {at}": None for at in range(20)}, lambda number: type("Small", (), {"__slots__": ()})],
    ids=["a thing with parts", "the words of a dictionary", "a class"])
def test_what_python_does_not_say_of_sizes_is_weighed(make):
    def in_use():
        return kept_memory._pythons_own()[0] + kept_memory._the_c_librarys()[0]

    make(0)
    before = in_use()
    kept = [make(number) for number in range(5000)]
    took = in_use() - before - sys.getsizeof(kept)
    weighing = kept_memory._Weighing([], 0)
    weighed = sum(weighing.kind(each) if isinstance(each, type) else weighing.weigh(each) for each in kept)
    assert abs(weighed - took) < took * 0.1, "this Python keeps its things in another way: part of Hermes loses its name in Insights"


def test_one_that_does_not_say_takes_no_other_name_away(monkeypatch):
    def nobody():
        raise OSError

    monkeypatch.setattr(kept_memory, "_the_c_librarys", nobody)
    monkeypatch.setattr(kept_memory, "_pythons_own", lambda: (50, 30))
    assert kept_memory._parts_of_its_own(100, 5) == {"objects": 50, "threads": 5, "free": 30, "not_named": 15}


def test_windows_pages_are_the_parts_of_its_map():
    from agent_runtime.observability.windows_memory import Piece, parts_of

    page = 4096
    pieces = [Piece(10 * page, 4 * page, 10 * page, True, False),  # what was asked for
              Piece(20 * page, 2 * page, 20 * page, True, True), Piece(22 * page, 3 * page, 20 * page, True, False),  # a stack with its guard
              Piece(40 * page, 8 * page, 40 * page, False, False)]  # a library
    can_be_shared, with_three = 256, 256 | 3 << 5
    pages = [number << 12 for number in (10, 11, 13, 21, 22, 24)] + [40 << 12, 41 << 12 | can_be_shared | 1 << 5, 42 << 12 | with_three, 47 << 12 | with_three]
    shares = parts_of(pieces, pages)
    assert shares == (6 * page, 3 * page, 2 * page, 2 * page) and shares.own + shares.files_here + shares.files_shared == len(pages) * page


@pytest.mark.skipif(sys.platform != "linux", reason="the parts are Linux's")
def test_the_parts_add_up_to_all_that_is_in_memory():
    kept = ["x" * 5000 + str(number) for number in range(4000)]
    growth = Growth()
    kept += ["y" * 5000 + str(number) for number in range(4000)]
    now = kept_memory._memory()
    with open("/proc/self/statm", encoding="ascii") as said:
        whole = int(said.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    assert abs(sum(now.values()) - whole) < 4 * MB and min(now.values()) >= 0
    # MUTATION: leave out what is larger than 512 bytes and the new texts are in the part without a name.
    then, after = growth.said()["memory"]["objects"]
    assert 15 * MB < after - then < 30 * MB and len(kept) == 8000


def test_every_object_is_told_from_its_neighbour():
    things, seen = [[] for _ in range(50_000)], kept_memory._Seen()
    # MUTATION: drop a bit more of the address and two lists that lie side by side are one.
    assert all([seen.add(thing) for thing in things]) and not any([seen.add(thing) for thing in things])


def test_it_waits_while_somebody_else_works():
    way = kept_memory._GivesWay(0.2)
    over = threading.Event()

    def computes():
        while not over.is_set():
            sum(range(200))

    thread = threading.Thread(target=computes)
    thread.start()
    time.sleep(0.05)
    began = time.monotonic()
    for _ in range(50):
        way()
    over.set()
    thread.join(5)
    # It waited as long as it has patience for, and then no more.
    assert way._patience <= 0 and time.monotonic() - began >= 0.15
