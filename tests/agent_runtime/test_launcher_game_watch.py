"""Slice G1 of launcher supervision: the game watch (row RT-GAME-PROCESS-WATCH).

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher.
The pure rows drive ``game_watch.on_poll``; the wiring cases
drive ``LauncherWatchdog`` / ``GameWatcher`` with a scripted probe; the bootstrapper case runs real
processes. Autouse conftest fixtures isolate the runtime root.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.launcher_supervision import launcher_supervision_games_dir
from agent_runtime.launcher_supervision import LauncherBeat, LauncherState, LauncherWatchdog
from agent_runtime.launcher_supervision import game_watch
from agent_runtime.launcher_supervision import GameRecord, GameWatcher, Outcome, ProcessProbe

_GAME = {"session_id": "play_1", "canonical_game_id": "game_x", "mapping_id": "map_1", "title": "X",
         "pid": 4321, "executable": "/games/x/x.bin", "install_dir": "/games/x", "started_at": "2026-10-29T10:00:00Z"}


def _beat(state: LauncherState = LauncherState.RUNNING, *, pid: int = 100, supervise: bool = True, seq: int = 1,
          game: dict | None = None, window_visible: bool = True) -> LauncherBeat:
    return LauncherBeat(seq=seq, pid=pid, state=state, window_visible=window_visible, executable="/opt/launcher",
                        build=None, supervise=supervise, game=game)


# ── the end verdict ──────────────────────────────────────────────────────────


def _record(**fields) -> GameRecord:
    base = game_watch.parse_game(_GAME, now=1000.0, pid_create_time=None)
    assert base is not None
    return GameRecord(**{**{name: getattr(base, name) for name in GameRecord.__slots__}, **fields})


def test_nothing_found_inside_the_start_grace_is_not_an_end():
    record = _record()
    for now in (1010.0, 1030.0, 1059.0):
        record, _ = game_watch.on_poll(record, False, now)
    assert record.active and record.misses == 0


def test_two_consecutive_misses_end_the_game_and_one_does_not():
    record, _ = game_watch.on_poll(_record(), False, 1065.0)
    assert record.active and record.misses == 1
    record, _ = game_watch.on_poll(record, True, 1070.0)  # seen again: the count resets
    record, _ = game_watch.on_poll(record, False, 1075.0)
    assert record.active
    record, write = game_watch.on_poll(record, False, 1080.0)
    assert (record.outcome, record.ended_epoch, write) == (Outcome.EXITED, 1075.0, True)


@pytest.mark.parametrize(("found", "ended"), [
    pytest.param({1005.0, 1010.0}, 1015.0, id="a game of a few seconds, closed inside the grace"),
    pytest.param({1005.0, 1040.0}, 1045.0, id="a slow starter: its launcher goes, the game comes later"),
    pytest.param(set(), 1065.0, id="never found by a poll: ends when the watch gives up"),
])
def test_a_game_ends_when_it_was_first_missed(found, ended):
    record = _record()
    for now in range(1005, 1070, 5):
        record, _ = game_watch.on_poll(record, float(now) in found, float(now))
    assert (record.outcome, record.ended_epoch) == (Outcome.EXITED, ended)


def test_a_game_a_booting_harness_found_ends_when_it_was_first_missed():
    probe, ended, now = _Probe(True), [], [1010.0]
    _on_disk(_record())
    watcher = GameWatcher(on_ended=lambda record, still: ended.append(record.ended_epoch), probe=probe,
                          clock=lambda: now[0], poll_seconds=3600.0)
    try:
        watcher.resume()
        probe.is_running = False
        for now[0] in (1015.0, 1060.0, 1065.0):
            watcher.poll_once()
    finally:
        watcher.stop()
    assert ended == [1015.0]


def test_last_seen_is_refreshed_every_sixty_seconds_while_it_runs():
    record, write = game_watch.on_poll(_record(), True, 1030.0)
    assert (record.last_seen_epoch, write) == (1000.0, False)
    record, write = game_watch.on_poll(record, True, 1061.0)
    assert (record.last_seen_epoch, write) == (1061.0, True)


# ── restart mid-game ─────────────────────────────────────────────────────────


class _Probe(ProcessProbe):
    def __init__(self, running: bool) -> None:
        self.is_running = running

    def create_time(self, pid):
        return 5.0

    def running(self, record):
        return self.is_running


def _on_disk(record: GameRecord) -> None:
    path = launcher_supervision_games_dir() / f"{record.session_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record.to_json()), encoding="utf-8")


def _stored(session_id: str = "play_1") -> dict:
    return json.loads((launcher_supervision_games_dir() / f"{session_id}.json").read_text(encoding="utf-8"))


def test_a_booting_harness_closes_a_gone_game_as_lost_with_no_end_time():
    _on_disk(_record(last_seen_epoch=1060.0))
    watcher = GameWatcher(on_ended=lambda record, still: None, probe=_Probe(False), clock=lambda: 9000.0)

    assert watcher.resume() == []
    stored = _stored()
    assert (stored["outcome"], stored["ended_at"], stored["last_seen_epoch"]) == (Outcome.LOST, None, 1060.0)


def test_a_booting_harness_keeps_watching_a_game_still_running():
    _on_disk(_record())
    watcher = GameWatcher(on_ended=lambda record, still: None, probe=_Probe(True), poll_seconds=3600.0)
    try:
        assert [record.session_id for record in watcher.resume()] == ["play_1"]
        assert watcher.watching
        assert _stored()["outcome"] == Outcome.STILL_RUNNING
    finally:
        watcher.stop()


# ── the wiring ───────────────────────────────────────────────────────────────


class _Relauncher:
    def __init__(self) -> None:
        self.spawned: list[list[str]] = []
        self.spawn_done = threading.Event()

    def same_executable(self, pid, executable):
        return True

    def signin(self):
        return "s1"

    def kill(self, pid, create_time):
        return True

    def environment(self, pid):
        return {"LAUNCHER_OWN": "1"}

    def spawn(self, argv, environ):
        self.spawned.append(list(argv))
        self.spawn_done.set()
        return SimpleNamespace(pid=4242, poll=lambda: 1)


class _Effects:
    def __init__(self) -> None:
        self.drained: list[str] = []

    def note_end(self, word):
        pass

    def drain(self, word, pid):
        self.drained.append(word)

    def may_relaunch(self):
        return True


def _watchdog(*, service: bool, probe: _Probe, relauncher: _Relauncher, effects: _Effects,
              clock=lambda: 1000.0) -> LauncherWatchdog:
    holder: dict = {}
    watcher = GameWatcher(on_ended=lambda record, still: holder["dog"]._game_ended(record, still), probe=probe,
                          clock=clock, poll_seconds=3600.0)
    dog = LauncherWatchdog(parent_pid=100, effects=effects, tick_seconds=3600.0, clock=clock, relauncher=relauncher,
                           service=service, game_watcher=watcher, poll_seconds=3600.0)
    holder["dog"] = dog
    return dog


@pytest.mark.parametrize(("service", "watching"), [(False, False), (True, True)])
def test_watching_needs_a_service_runtime(service, watching):
    dog = _watchdog(service=service, probe=_Probe(True), relauncher=_Relauncher(), effects=_Effects())
    try:
        assert dog.beat(_beat(LauncherState.CLOSING_FOR_GAME, pid=os.getpid(), game=_GAME)) is watching
    finally:
        dog.stop()


def test_a_game_none_of_whose_locators_resolve_is_not_watched():
    dog = _watchdog(service=True, probe=_Probe(False), relauncher=_Relauncher(), effects=_Effects())
    try:
        assert dog.beat(_beat(LauncherState.CLOSING_FOR_GAME, pid=os.getpid(), game=_GAME)) is False
        assert not (launcher_supervision_games_dir() / "play_1.json").exists()
    finally:
        dog.stop()


# ── real processes ───────────────────────────────────────────────────────────


def _walk_only(monkeypatch, *popens: subprocess.Popen) -> None:
    """Confine ``psutil.process_iter`` to the test's own children (FH-GAME-WATCH-TEST-READS-THE-MACHINES-
    REAL-PROCESSES): the real walk realpath()s every process's exe on the box, and one running from the
    real ``~/.hermes/tools`` trips ``home_io_guard``. Each child is still read live through ``psutil``,
    so a killed one drops out exactly as it would from the real table."""
    import psutil

    def process_iter(attrs=None, ad_value=None):
        for child in popens:
            try:
                process = psutil.Process(child.pid)
                process.info = process.as_dict(attrs, ad_value)
            except psutil.NoSuchProcess:
                continue
            yield process

    monkeypatch.setattr(psutil, "process_iter", process_iter)


@pytest.mark.skipif(sys.platform == "win32", reason="copies a POSIX binary into the install folder")
def test_a_bootstrapper_that_exits_at_once_while_its_game_runs_is_still_watched(tmp_path, monkeypatch):
    install_dir = tmp_path / "Game"
    install_dir.mkdir()
    game_binary = install_dir / "game_bin"
    shutil.copy(shutil.which("sleep"), game_binary)
    game = subprocess.Popen([str(game_binary), "60"])
    bootstrapper = subprocess.Popen([sys.executable, "-c", "pass"])
    bootstrapper.wait(10)
    _walk_only(monkeypatch, game, bootstrapper)
    watcher = GameWatcher(on_ended=lambda record, still: None, poll_seconds=3600.0)
    try:
        handed = {**_GAME, "pid": bootstrapper.pid, "executable": None, "install_dir": str(install_dir)}
        assert watcher.handed(handed) == "watched"
        record = game_watch.load_records()[0]
        assert ProcessProbe().running(record) is True
        game.kill()
        game.wait(10)
        assert ProcessProbe().running(record) is False  # positive control: the folder is what matched
    finally:
        watcher.stop()
        if game.poll() is None:
            game.kill()
