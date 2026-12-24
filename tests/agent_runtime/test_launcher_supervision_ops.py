"""``launcher_beat`` on a real serve: the op, the re-targeted watch, the end reason on disk (W1).

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher. The owners
are real child processes standing in for a launcher; killing one runs no stop verb, exactly like a
crash. The pure table is ``tests/agent_runtime/test_launcher_supervision_policy.py``.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time

import pytest

from agent_runtime.vocabulary import parent_watch
from agent_runtime.launcher_supervision import LauncherWatchdog, parse_beat, policy, relaunch
from agent_runtime.serve import read_serve_ended
from agent_runtime.serve_process.manifest import ops_manifest
from tests.hermes_cli.test_harness_serve_parent_watch import WAIT, _owner, _serve, no_console_handler


def _beat_frame(pid: int, state: str = "running", seq: int = 1, *, supervise: bool = True) -> dict:
    return {"op": "launcher_beat", "id": f"beat-{seq}", "seq": seq, "pid": pid, "state": state,
            "window_visible": True, "executable": sys.executable, "build": {"commit": "test"},
            "supervise": supervise}


def _send(pipe, frame: dict) -> None:
    import json

    pipe._queue.put(json.dumps(frame) + "\n")


def test_the_op_is_advertised_on_local_transports_and_never_to_a_device():
    assert "launcher_beat" in ops_manifest(transport="stdio")["ops"]  # positive control
    assert "launcher_beat" in ops_manifest(transport="socket")["ops"]
    assert "launcher_beat" not in ops_manifest(transport="gateway")["ops"]


def test_a_beat_moves_the_watch_and_the_first_owner_exiting_then_changes_nothing(no_console_handler, monkeypatch):
    monkeypatch.setattr(parent_watch, "PARENT_POLL_SECONDS", 0.1)
    first, second = _owner(), _owner()
    try:
        pipe, sink, thread, result = _serve(first.pid)
        sink.wait_for("ready")
        # supervise: false so the second owner's exit drains (a supervised one is relaunched, W2).
        _send(pipe, _beat_frame(second.pid, supervise=False))
        ok = sink.wait_for("launcher_beat_ok")
        assert (ok["seq"], ok["watching"]) == (1, False)
        first.kill()
        first.wait(10)
        time.sleep(1.5)
        assert "parent_exited" not in {f.get("event") for f in sink.frames()}, "the old pid still owned the runtime"
        second.kill()
        second.wait(10)
        sink.wait_for("parent_exited")
        sink.wait_for("drain_complete")
        thread.join(WAIT)
        assert not thread.is_alive() and result["code"] == 0
        from agent_runtime.install_roots import roots

        assert (read_serve_ended(roots.store_root(), os.getpid()) or {}).get("reason") == "parent_exited"
    finally:
        for owner in (first, second):
            if owner.poll() is None:
                owner.kill()


def test_a_launcher_that_beat_quitting_ends_the_runtime_as_launcher_quit(no_console_handler, monkeypatch):
    monkeypatch.setattr(parent_watch, "PARENT_POLL_SECONDS", 0.1)
    owner = _owner()
    try:
        pipe, sink, thread, result = _serve(owner.pid)
        sink.wait_for("ready")
        _send(pipe, _beat_frame(owner.pid, state="quitting"))
        sink.wait_for("launcher_beat_ok")
        owner.kill()
        owner.wait(10)
        sink.wait_for("launcher_quit")
        sink.wait_for("drain_complete")
        thread.join(WAIT)
        assert not thread.is_alive() and result["code"] == 0
        from agent_runtime.install_roots import roots

        assert (read_serve_ended(roots.store_root(), os.getpid()) or {}).get("reason") == "launcher_quit"
    finally:
        if owner.poll() is None:
            owner.kill()


@pytest.mark.parametrize("stopping", [True, False], ids=["stopping", "serving"])
def test_a_runtime_told_to_stop_leaves_its_launcher_alone(no_console_handler, monkeypatch, stopping):
    """A drawing holds the drain while the launcher, on its next runtime, is silent here and is then quit."""
    monkeypatch.setattr(parent_watch, "PARENT_POLL_SECONDS", 0.05)
    monkeypatch.setattr(policy, "HANG_SECONDS", 0.3)
    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0,) * 3)
    monkeypatch.setitem(LauncherWatchdog.__init__.__kwdefaults__, "tick_seconds", 0.05)
    started: list[list[str]] = []
    monkeypatch.setattr(relaunch.Relauncher, "spawn", lambda self, argv, environ: started.append(argv[1:]))
    drawing, release, owner = threading.Event(), threading.Event(), _owner()
    pipe, sink, thread, result = _serve(None, dispatch=lambda argv: drawing.set() or (release.wait(WAIT) and 0))
    try:
        sink.wait_for("ready")
        _send(pipe, {"id": "draw", "argv": ["harness", "characters", "rows", "--draft", "d1"]})
        assert drawing.wait(WAIT)
        if stopping:
            _send(pipe, {"op": "drain"})
            sink.wait_for("draining")
        _send(pipe, _beat_frame(owner.pid))
        sink.wait_for("launcher_beat_ok")
        if stopping:
            time.sleep(0.8)
            assert owner.poll() is None, "a stopping runtime ended the launcher"
            owner.kill()
        owner.wait(10)
        time.sleep(0.3)
        assert started == ([] if stopping else [["--harness-relaunch=hung"]])
        release.set()
        if stopping:
            sink.wait_for("drain_complete")
            assert [f["code"] for f in sink.frames() if f.get("id") == "draw" and "code" in f] == [0], "the drawing is finished"
    finally:
        release.set()
        pipe.close()
        thread.join(WAIT)
        owner.kill()


def test_an_unreadable_beat_is_answered_typed_and_supervises_nothing(no_console_handler):
    pipe, sink, thread, _result = _serve(None)
    try:
        sink.wait_for("ready")
        _send(pipe, {**_beat_frame(os.getpid()), "state": "napping"})
        refused = sink.wait_for("error")
        assert (refused["error"], refused["field"]) == ("invalid_launcher_beat", "state")
        assert "launcher_beat_ok" not in {f.get("event") for f in sink.frames()}
    finally:
        pipe.close()
        thread.join(WAIT)


class _Effects:
    def __init__(self) -> None:
        self.drained: list[str] = []
        self.noted: list[str] = []
        self.done = threading.Event()

    def note_end(self, word: str) -> None:
        self.noted.append(word)

    def drain(self, word: str, pid: int | None) -> None:
        self.drained.append(word)
        self.done.set()


def test_only_the_connection_that_beat_can_drop_it(caplog):
    beat = parse_beat({k: v for k, v in _beat_frame(os.getpid()).items() if k not in {"op", "id"}})
    effects = _Effects()
    watchdog = LauncherWatchdog(parent_pid=None, effects=effects, tick_seconds=3600.0)
    beating, other = object(), object()
    try:
        with caplog.at_level(logging.INFO, logger="agent_runtime.launcher_supervision.watchdog"):
            watchdog.beat(beat, connection=beating)
            watchdog.connection_closed(other)
            assert "event=connection_dropped" not in caplog.text
            watchdog.connection_closed(beating)
        assert "event=connection_dropped" in caplog.text
        assert "event=retargeted" in caplog.text
        assert effects.drained == [], "a dropped connection is not a crash"
    finally:
        watchdog.stop()


def test_a_reused_pid_is_not_the_launcher_it_replaced():
    owner = _owner()
    try:
        fired = threading.Event()
        created = parent_watch.process_create_time(owner.pid)
        assert created is not None
        live = parent_watch.start_parent_watch(owner.pid, fired.set, poll_seconds=0.05, create_time=created)
        assert not fired.wait(0.5)  # positive control: the right creation time is the launcher
        live.disarm()
        if sys.platform == "win32":
            pytest.skip("Windows holds a SYNCHRONIZE handle; pid reuse cannot fool it")
        reused = parent_watch.start_parent_watch(owner.pid, fired.set, poll_seconds=0.05, create_time=created - 60)
        assert fired.wait(10)
        reused.disarm()
    finally:
        owner.kill()
        owner.wait(10)
