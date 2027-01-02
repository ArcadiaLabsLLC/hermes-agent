"""Whether a step of a start worked or waited, and on what: only where Eternia records it, and nothing stays behind."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from agent_runtime.observability import start_record as record
from hermes_cli.fork_install import spent


def _run(tmp_path, code, *, word="waits", **more):
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HERMES_LAUNCHER_SPAWNED": "1", "HERMES_HOME": str(home), "PYTHONPATH": os.pathsep.join(sys.path)} | more
    env.pop("HERMES_RECORD_LOADS", None)
    if word:
        env["HERMES_RECORD_LOADS"] = word
    ran = subprocess.run([sys.executable, "-c", "import json, os, sys\nbefore = os.stat, open\nfrom hermes_cli import fork_install\n"
                          + textwrap.dedent(code), "harness", "serve"], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60, check=False)
    assert ran.returncode == 0, ran.stderr[-2000:]
    return json.loads(ran.stdout)


_A_START = """
import asyncio, pathlib, socket, sqlite3, subprocess, time
from agent_runtime.observability import first_reached, start_step, what_it_did_at_the_start, what_it_waited_for
fork_install.watch_the_start()
home = pathlib.Path(os.environ["HERMES_HOME"])
class Own(sqlite3.Connection): pass
with start_step("files"):
    (home / "kept").mkdir()
    with open(home / "kept" / "a.txt", "w") as kept:
        kept.write("x")
        os.fsync(kept.fileno())
    for _ in range(300):
        os.path.exists(home / "kept" / "nobody")
    os.listdir(home.parent)
    db = sqlite3.connect(home / "kept" / "a.db")
    with db:
        db.execute("create table t (a)")
        db.executemany("insert into t values (?)", [(1,), (2,)])
    assert db.execute("select a from t").fetchall() == [(1,), (2,)]
    db.cursor().execute("select 2")
    db.close()
    sqlite3.connect(home / "kept" / "a.db", factory=Own).execute("select 1").connection.close()
    time.sleep(0.05)
first_reached("can send")
with start_step("others"):
    with socket.create_server(("127.0.0.1", 0)) as there:
        port = there.getsockname()[1]
        socket.create_connection(("127.0.0.1", port)).close()
    try:
        socket.create_connection(("127.0.0.1", port), timeout=5)
    except OSError:
        pass
    subprocess.run([sys.executable, "-c", "pass", "--a-secret"], check=True)
    async def dial():
        try:
            await asyncio.open_connection("127.0.0.1", port)
        except OSError:
            pass
    asyncio.run(dial())
start, waits = what_it_did_at_the_start(None), what_it_waited_for()
print(json.dumps([start, waits, port]))
"""


def _step(start, name):
    at = next(at for at, step in enumerate(start["steps"]) if step[0] == name)
    process, own = start["spent"][at]
    return dict(zip(start["columns"], own or process, strict=True)), start["steps"][at]


def test_a_start_says_what_it_waited_for(tmp_path):
    start, waits, port = _run(tmp_path, _A_START)
    files, _ = _step(start, "files")
    # MUTATION: count an answer of no as found and nobody is missing.
    assert files["files_opened"] == 1 and files["changed"] == 1 and files["folders_listed"] == files["forced_to_disk"] == 1
    assert files["found_nothing"] >= 300 and files["again"] >= 299
    # MUTATION: time the cursor alone and only what a cursor was asked counts.
    assert files["database"] == 10 and files["database_us"] > 0
    assert files["pauses"] == 1 and files["pauses_us"] >= 50_000
    assert [name for name, _spent in start["until"]] == ["can send"]
    # MUTATION: count asyncio's own connect as well and its one is there twice.
    assert [[each[2], each[3]] for each in waits["connections"]] == [[port, "answered"], [port, "refused"], [port, "refused"]]
    began, there, ran, name = waits["programs"][0]
    assert name == os.path.basename(sys.executable) and 0 < there <= ran and began > 0


def test_what_a_start_waited_for_is_told_without_what_is_private(tmp_path):
    start, waits, _port = _run(tmp_path, _A_START, PYTHONPYCACHEPREFIX=str(tmp_path / "compiled"))
    told = json.dumps([start, waits])
    assert any(each[0] == "hermes_code" for each in waits["folders_until_can_send"])
    # MUTATION: tell the whole line of a program and its secret is here.
    assert "a-secret" not in told and tmp_path.name not in told and "nobody" not in told
    assert ["hermes_home", "kept"] in [each[:2] for each in waits["folders_until_can_send"]]


def test_everything_is_given_back_and_works_meanwhile(tmp_path):
    assert _run(tmp_path, """
        import builtins, io
        from hermes_cli.fork_install import load_watch
        class Kept:
            look = os.stat
        meanwhile = [os.stat is not before[0], os.stat in os.supports_follow_symlinks, Kept().look(".").st_mode > 0]
        load_watch.waits.told()
        print(json.dumps([meanwhile, os.stat is before[0], builtins.open is before[1] is io.open, len(os.supports_fd),
                          Kept().look(".").st_mode > 0]))""") == [[True] * 3, True, True, len(os.supports_fd), True]


def test_every_look_is_counted_and_one_in_many_timed(tmp_path):
    """There are 80,000 of them in a start on Windows."""
    calls, timed, told, ours = _run(tmp_path, """
        from hermes_cli.fork_install import load_watch, wait_watch
        watch, before, clock = load_watch.waits, load_watch.waits.counted()[1], wait_watch._now
        asked = 0
        def now():
            global asked
            asked += 1
            return clock()
        wait_watch._now = now
        for number in range(1700):
            os.path.lexists(f"/nowhere/{number % 10}")
        wait_watch._now = clock
        counts = dict(zip(watch.columns, (a - b for a, b in zip(watch.counted()[1], before))))
        waits = watch.told()
        print(json.dumps([[counts["looked_at"], counts["found_nothing"], counts["again"]], asked, waits["timed_one_in"],
                          counts["looked_at_us"] > 0]))""")
    assert calls == [1700, 1700, 1690] and timed == 200 and told == {"looked_at": 17} and ours


def test_a_start_nobody_records_has_none_of_it(tmp_path):
    assert _run(tmp_path, """
        fork_install.watch_the_start()
        from agent_runtime.observability import what_it_waited_for
        print(json.dumps([os.stat is before[0], "hermes_cli.fork_install.wait_watch" in sys.modules, what_it_waited_for()]))""",
                word=None) == [True, False, None]


@pytest.fixture
def looks(monkeypatch):
    monkeypatch.setattr(record, "_start", record._Start())
    record.import_marks_from(dict, look=spent.look)


def test_a_step_says_what_its_own_thread_did(looks):
    """MUTATION: give the process's alone and a step that only waited has worked all the time."""
    def compute():
        ends = time.monotonic() + 0.15
        while time.monotonic() < ends:
            pass

    other = threading.Thread(target=compute)
    with record.start_step("waits"):
        other.start()
        other.join()
    begun = record.start_was("handed over", time.monotonic(), None)
    handed = threading.Thread(target=record.step_ended, args=(begun,))
    handed.start()
    handed.join()
    (waited, _), (process, own) = record.what_it_did_at_the_start(None)["spent"], record.what_it_did_at_the_start(None)["spent"][0]
    assert sum(process) > 60_000 and (own is None or sum(own) < 50_000), waited
    assert record.what_it_did_at_the_start(None)["spent"][1][1] is None
