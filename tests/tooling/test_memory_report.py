"""What ``scripts/memory_report.py`` says changed; the measuring is the merge gate's."""

import json
import subprocess
import sys

import psutil

from scripts import memory_report
from scripts.memory_report import MB, told


def test_what_changed_stands_last_and_small_changes_do_not(capsys):
    def stop(**lists):
        return {"5 agents": {"largest lists": {name: size * MB for name, size in lists.items()}}}

    told(stop(prices=26, words=3, new=2), stop(prices=8, words=2.5, gone=4), "main")
    changed = capsys.readouterr().out.split("\n\n")[-1]
    assert [line.split()[:3] for line in changed.splitlines()[1:]] == [["+18.0", "MB", "prices"], ["-4.0", "MB", "gone"], ["+2.0", "MB", "new"]]


def test_a_serve_that_a_starter_started_is_found_and_ended_with_it(tmp_path, monkeypatch):
    """An environment's python.exe on Windows is a small program that starts the real one and waits for it."""

    hermes = memory_report.Hermes.__new__(memory_report.Hermes)
    hermes.box, rows = tmp_path, tmp_path / "runtime" / "serve_instances"
    rows.mkdir(parents=True)
    starts = "import subprocess, sys; child = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE); print(child.pid, flush=True); child.wait()"
    hermes.serve = subprocess.Popen([sys.executable, "-c", starts], stdout=subprocess.PIPE, text=True)
    serve = psutil.Process(int(hermes.serve.stdout.readline()))
    (rows / "1.json").write_text(json.dumps({"pid": 1, "starter_pid": 2, "port": 7}), encoding="utf-8")
    assert hermes._port() is None
    (rows / f"{serve.pid}.json").write_text(json.dumps({"pid": serve.pid, "starter_pid": hermes.serve.pid, "port": 8}), encoding="utf-8")
    assert hermes._port() == 8
    monkeypatch.setattr(memory_report.sys, "platform", "win32")
    # MUTATION: end the starter alone and the serve runs on.
    memory_report.end(hermes.serve)
    assert hermes.serve.poll() is not None and not serve.is_running()
    hermes.serve.stdout.close()
