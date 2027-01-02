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
        self.tools = [{"name": f"{home} a tool"}]
        self._cached_system_prompt = f"{home} " + "p" * 30_000


@pytest.fixture
def agents(monkeypatch):
    runner = SimpleNamespace(_agent_cache={"a": (_Agent("anna", 4), "sig"), "b": (_Agent("bert", 2), "sig"), "c": (_Agent("anna", 1), "sig")})
    monkeypatch.setitem(sys.modules, "gateway.run", SimpleNamespace(_gateway_runner_ref=lambda: runner))
    return runner._agent_cache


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


def test_a_part_nobody_named_goes_by_its_own_name(agents):
    agents["a"][0]._what_an_update_calls_it = ["m" * 200_000]
    first, _ = what_is_kept()["agents"]
    assert 200_000 < first["estimated"]["_what_an_update_calls_it"] < 201_000


def test_agents_that_are_not_found_are_not_none_of_them(monkeypatch):
    monkeypatch.setitem(sys.modules, "gateway.run", SimpleNamespace(_gateway_runner_ref=lambda: SimpleNamespace(_agents_by_another_name={})))
    monkeypatch.setitem(sys.modules, "hermes_cli.plugins", SimpleNamespace())
    counts = what_is_kept()["counts"]
    # MUTATION: count none and an update that renames the list reads as a program without agents.
    assert counts["agents"] is counts["built"] is counts["messages"] is None


@pytest.mark.parametrize(("name", "where"), [
    (kept_memory.RUNNER, "gateway/run.py"), (kept_memory.BUILT_AGENTS, "gateway/run_runtime_init.py"),
    (kept_memory.AGENTS_OF_HOMES, "hermes_cli/plugins.py"), ("_session_db", "agent/agent_init.py"),
    *((name, "agent") for name in kept_memory._KINDS_OF_AN_AGENT)])
def test_what_insights_looks_up_is_there(name, where):
    place = Path(loaded_code._ROOT, where)
    files = [place] if place.is_file() else place.rglob("*.py")
    assert any(re.search(rf"(^|[. ]){name}\b[^=\n]* = ", file.read_text(encoding="utf-8"), re.MULTILINE) for file in files), (
        f"Insights no longer finds {name}: nothing in {where} sets it any more. Look what the update calls it now and put that into "
        "agent_runtime/observability/kept_memory.py; until then the page says it could not look.")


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
