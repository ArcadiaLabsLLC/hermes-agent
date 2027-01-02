"""What each module costs when it loads, as Hermes tells it to Eternia's Insights."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap

import pytest

from hermes_cli.fork_install import load_watch

_MODULES = {
    "lw_root": "import lw_heavy, lw_registers, lw_plain\ntry: import lw_broken\nexcept ImportError: pass\ndef go(): return lw_heavy.work()\n",
    "lw_heavy": "import lw_inner\nkept = [bytes([n % 250]) * 1000 for n in range(20_000)]\ndef work(): return 1\n",
    "lw_inner": "total = sum(range(3_000_000))\ndef never_called(): pass\n",
    "lw_registers": "def put(f): return f\n@put\ndef later(): pass\nclass Thing:\n    def __init__(self): pass\nit = Thing()\n",
    "lw_plain": "ONE = 1\n",
    "lw_broken": "def f(): pass\nraise ImportError('an optional library')\n",
    "lw_late": "def only_after_the_word(): pass\n",
}


def _run(tmp_path, code, *, word="used", mark="1", argv=("harness", "serve")):
    for name, source in _MODULES.items():
        (tmp_path / f"{name}.py").write_text(source)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), *sys.path]), "HERMES_LAUNCHER_SPAWNED": mark}
    env.pop(load_watch.ASKED, None)
    if word is not None:
        env[load_watch.ASKED] = word
    ran = subprocess.run([sys.executable, "-c", "import json, os, sys\nfrom hermes_cli import fork_install\n" + textwrap.dedent(code),
                          *argv], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert ran.returncode == 0, ran.stderr[-2000:]
    return json.loads(ran.stdout)


_A_START = """
from agent_runtime.observability import first_reached
from hermes_cli.fork_install.load_watch import note_first_word
import lw_root
first_reached("can send")
lw_root.go()
note_first_word()
import lw_late
lw_late.only_after_the_word()
told = fork_install.what_loading_cost()
print(json.dumps([told, fork_install.what_loading_cost(), "HERMES_RECORD_LOADS" in os.environ]))
"""


def _rows(told):
    rows = [dict(zip(told["columns"], row, strict=True)) for row in told["modules"]]
    return {row["module"]: row for row in rows if (row["module"] or "").startswith("lw_")}


@pytest.mark.parametrize("argv, mark, word", [(("harness", "serve"), "0", "used"), (("chat",), "1", "used"),
                                              (("harness", "serve"), "1", "yes"), (("harness", "serve", "recover"), "1", "used"), (("harness", "serve"), "1", None)])
def test_only_a_start_that_eternia_records_is_recorded(tmp_path, argv, mark, word):
    told = _run(tmp_path, """
        import importlib._bootstrap as bootstrap
        print(json.dumps([fork_install.what_loading_cost(), "HERMES_RECORD_LOADS" in os.environ,
                          bootstrap._load_unlocked.__qualname__, sys.monitoring.get_tool(3)]))""", argv=argv, mark=mark, word=word)
    assert told == [None, False, "_load_unlocked", None]


def test_a_start_is_told_once_by_what_each_module_costs_itself(tmp_path):
    told, again, still_there = _run(tmp_path, _A_START)
    assert again is None and not still_there
    rows = _rows(told)
    assert (rows["lw_heavy"]["by_module"], rows["lw_inner"]["by_module"]) == ("lw_root", "lw_heavy")
    assert rows["lw_inner"]["parent"] == rows["lw_heavy"]["id"] and rows["lw_heavy"]["parent"] == rows["lw_root"]["id"]
    assert rows["lw_root"]["parent"] is None and {row["thread"] for row in rows.values()} == {0}
    assert {name for name, row in rows.items() if row["outcome"] != "loaded"} == {"lw_broken"}
    # MUTATION: count what it brings in as its own and lw_heavy takes lw_inner's time.
    assert rows["lw_inner"]["own_us"] > 5_000 and rows["lw_root"]["own_us"] < rows["lw_inner"]["own_us"] / 2
    assert rows["lw_root"]["took_us"] > rows["lw_inner"]["took_us"] and rows["lw_root"]["began_us"] <= rows["lw_heavy"]["began_us"]
    assert told["ended"] == "stop" and told["own_cost_us"] > 0 < told["modules_before"] and told["kind"] == "used"
    _adds_up(told)
    text = json.dumps(told)
    assert str(tmp_path) not in text and ".py" not in text


def _adds_up(told):
    own = [row[told["columns"].index("own_bytes")] for row in told["modules"]]
    if told["counted_bytes"] is not None:
        assert sum(own) + told["unassigned_bytes"] == told["counted_bytes"]


def test_pythons_own_memory_is_exact_for_each_module(tmp_path):
    told, *_ = _run(tmp_path, _A_START, word="memory")
    rows = _rows(told)
    assert told["memory_is"] == "python" and not {row["used"] for row in rows.values()} - {None}
    # MUTATION: read the process's memory here too and the small one is 0 or a whole page.
    assert 20e6 < rows["lw_heavy"]["own_bytes"] < 21.5e6 and 0 < rows["lw_plain"]["own_bytes"] < 20_000
    _adds_up(told)


def test_what_another_thread_took_meanwhile_is_said(tmp_path):
    """Its 20 MB stand on the module that was loading, and beside them that they may be another's."""
    (tmp_path / "lw_waits.py").write_text("import threading\nthreading.began.set()\nthreading.ended.wait(20)\n")
    told = _run(tmp_path, """
        import threading
        import lw_plain
        threading.began, threading.ended = threading.Event(), threading.Event()
        def other():
            threading.began.wait(20)
            threading.kept = [bytes([n % 250]) * 1000 for n in range(20_000)]
            threading.ended.set()
        threading.Thread(target=other).start()
        import lw_waits, lw_heavy
        print(json.dumps(fork_install.what_loading_cost()))""", word="memory")
    rows = _rows(told)
    assert 20e6 < rows["lw_waits"]["own_bytes"] < 21.5e6 and rows["lw_waits"]["unsure_bytes"] > 20e6
    assert rows["lw_plain"]["unsure_bytes"] == 0
    assert rows["lw_heavy"]["own_bytes"] > 20e6 and rows["lw_heavy"]["unsure_bytes"] < 1e6
    _adds_up(told)


def test_several_threads_count_nothing_twice(tmp_path):
    for n in range(4):
        (tmp_path / f"lw_t{n}.py").write_text("import time\nkept = [bytes([n % 250]) * 1000 for n in range(5_000)]\ntime.sleep(0.02)\n")
    told = _run(tmp_path, """
        import importlib, threading
        threads = [threading.Thread(target=importlib.import_module, args=(f"lw_t{n}",)) for n in range(4)]
        [each.start() for each in threads]; [each.join() for each in threads]
        print(json.dumps(fork_install.what_loading_cost()))""", word="memory")
    rows = _rows(told)
    assert len({row["thread"] for row in rows.values()}) == 4 and {row["parent"] for row in rows.values()} == {None}
    _adds_up(told)


def test_another_python_starts_unrecorded_and_says_so(tmp_path):
    told = _run(tmp_path, """
        from hermes_cli.fork_install import load_watch
        load_watch._passed_on, load_watch.TRIED_WITH = None, ((3, 99),)
        load_watch.record_if_asked({"HERMES_RECORD_LOADS": "used", "HERMES_LAUNCHER_SPAWNED": "1"}, sys.argv)
        import lw_root
        print(json.dumps([fork_install.what_loading_cost(), sys.monitoring.get_tool(3)]))""", word=None)
    assert told == [{"refused": "python_not_known"}, None]


def test_what_a_module_calls_while_it_loads_is_not_use(tmp_path):
    told, *_ = _run(tmp_path, _A_START)
    assert {name: row["used"] for name, row in _rows(told).items()} == {
        "lw_root": "first_word", "lw_heavy": "first_word", "lw_late": "later",
        "lw_inner": "not_seen", "lw_registers": "not_seen", "lw_plain": None, "lw_broken": None}


def test_without_that_choice_use_is_not_known(tmp_path):
    told, *_ = _run(tmp_path, _A_START, word="loads")
    assert told["kind"] == "loads" and {row["used"] for row in _rows(told).values()} == {None} and len(_rows(told)) == 7


def test_a_plugin_is_recorded_without_its_name(tmp_path):
    """It is not imported by its name, and its name is a person's choice."""
    (tmp_path / "mine.py").write_text("def register(ctx): pass\n")
    told = _run(tmp_path, f"""
        import importlib.util
        spec = importlib.util.spec_from_file_location("hermes_plugins.a_secret_plan", {str(tmp_path / "mine.py")!r})
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        module.register(None)
        print(json.dumps(fork_install.what_loading_cost()))""")
    (row,) = [dict(zip(told["columns"], row, strict=True)) for row in told["modules"] if told["packages"][row[0]][0] == "hermes_plugins"]
    assert row["module"] is None and row["used"] == "not_seen" and "a_secret_plan" not in json.dumps(told)


def test_loads_above_the_limit_are_counted(tmp_path):
    told = _run(tmp_path, """
        from hermes_cli.fork_install import load_watch
        load_watch.KEPT = len(load_watch._recorder.rows)
        import lw_root
        print(json.dumps(fork_install.what_loading_cost()))""")
    assert told["left_out"] == 6 and not _rows(told)
    _adds_up(told)


@pytest.mark.parametrize("first_word", [False, True])
def test_nobody_comes_for_it(tmp_path, first_word):
    """MUTATION: let it listen on and the last module is there."""
    told = _run(tmp_path, f"""
        from hermes_cli.fork_install import load_watch
        import lw_plain
        if {first_word}:
            load_watch.note_first_word()
            load_watch.AFTER_THE_FIRST_WORD_S = 0
        else:
            load_watch.LISTENS_S = 0
        import lw_late
        print(json.dumps([sys.monitoring.get_tool(3), fork_install.what_loading_cost()]))""")
    assert told[0] is None and set(_rows(told[1])) == {"lw_plain"}
    assert told[1]["ended"] == ("after_first_word" if first_word else "ten_minutes")
    _adds_up(told[1])


@pytest.mark.parametrize("argv, handed", [(("harness", "serve", "--service"), "loads"), (("harness", "serve", "recover", "--restart"), "loads"),
                                          (("harness", "serve", "recover", "--stop"), None), (("chat",), None)])
def test_only_the_program_to_come_gets_it_back(tmp_path, argv, handed):
    """This serve with another Python, and the one serve that a restart starts: Eternia asks that short command."""
    told = _run(tmp_path, """
        import subprocess
        from agent_runtime.serve.lifecycle.serve_lifecycle import recovery
        from hermes_cli.fork_install import load_watch
        again, started = {}, []
        load_watch.hand_on(again)
        subprocess.Popen = lambda argv, env, **how: started.append(env)
        recovery._spawn_replacement_serve(["hermes"], parent_pid=None)
        print(json.dumps([again.get(load_watch.ASKED), started[0].get(load_watch.ASKED), started[0]["HERMES_LAUNCHER_SPAWNED"],
                          os.environ.get(load_watch.ASKED), load_watch.recording_loads()]))""", word="loads", argv=argv)
    # MUTATION: leave ``hand_on`` out of the restart and the new serve is never told.
    assert told == [handed, handed, "1", None, "recover" not in argv and handed is not None]


def test_the_record_of_the_start_hands_it_out(tmp_path):
    """As the stop of a recording reads it, in the program that Eternia starts."""
    told = _run(tmp_path, """
        from agent_runtime.observability import what_loading_cost
        before = what_loading_cost()
        fork_install.watch_the_start()
        import lw_root
        print(json.dumps([before, what_loading_cost(), what_loading_cost()]))""")
    assert told[0] is told[2] is None and "lw_root" in _rows(told[1])
