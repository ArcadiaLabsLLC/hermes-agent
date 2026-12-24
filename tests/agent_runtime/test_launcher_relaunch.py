"""Slice W2 of launcher supervision: relaunch, the hang kill, the restart budget (row RT-LAUNCHER-RELAUNCH).

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher.
The pure rows drive ``policy``; the wiring cases drive ``LauncherWatchdog`` with a
recording relauncher; the identity, tree-safety and spawn cases touch real processes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from agent_runtime.launcher_supervision import launcher_supervision_state_path
from agent_runtime.launcher_supervision import LauncherBeat, LauncherState, LauncherWatchdog, policy, relaunch
from agent_runtime.launcher_supervision import RelaunchReason, Record, SupervisionState


def _beat(state: LauncherState = LauncherState.RUNNING, *, pid: int = 100, supervise: bool = True, seq: int = 1,
          window_visible: bool = True, game: dict | None = None, executable: str = "/opt/launcher") -> LauncherBeat:
    return LauncherBeat(seq=seq, pid=pid, state=state, window_visible=window_visible, executable=executable,
                        build={"commit": "abc"}, supervise=supervise, game=game)


def _beaten(state: LauncherState = LauncherState.RUNNING, **beat) -> SupervisionState:
    return policy.on_beat(SupervisionState(bound=True, watched_pid=100), _beat(state, **beat))[0]


def _crash(state: SupervisionState, now: float) -> tuple[SupervisionState, list]:
    """The watched launcher crashes at ``now``, then its relaunch beats as pid 100 again."""
    state, decisions = policy.on_pid_gone(state, 100, now=now)
    return policy.on_beat(state, _beat(seq=int(now) + 2))[0], decisions


# ── the table ────────────────────────────────────────────────────────────────


def test_three_crashes_in_ten_minutes_back_off_and_the_fourth_drains_restart_limit():
    state, made = _beaten(), []
    for now in (1000.0, 1100.0, 1200.0, 1300.0):
        state, decisions = _crash(state, now)
        made.append([(d.record, d.relaunch, d.delay, d.drain) for d in decisions])
    assert made == [
        [(Record.CRASHED, RelaunchReason.CRASHED, 2.0, None)],
        [(Record.CRASHED, RelaunchReason.CRASHED, 10.0, None)],
        [(Record.CRASHED, RelaunchReason.CRASHED, 30.0, None)],
        [(Record.CRASHED, None, 0.0, None), (Record.RESTART_LIMIT, None, 0.0, "launcher_restart_limit")],
    ]


def test_the_budget_is_a_rolling_window():
    state = _beaten()
    for now in (1000.0, 1100.0, 1200.0):
        state, _ = _crash(state, now)
    # 600 s after the first relaunch it has left the window: one more is allowed, at the third backoff.
    _, decisions = _crash(state, 1600.0)
    assert [(d.relaunch, d.delay) for d in decisions] == [(RelaunchReason.CRASHED, 30.0)]


def test_a_relaunch_no_beat_answers_within_sixty_awake_seconds_spends_the_budget_again():
    state, _ = policy.on_pid_gone(_beaten(), 100, now=1000.0)  # 2 s backoff, then 60 s to beat
    state, _ = policy.on_tick(state, 1000.0)
    wall, made = 1000.0, []
    for _ in range(62):
        wall += 1.0
        state, decisions = policy.on_tick(state, wall)
        made += decisions
    assert [(d.record, d.relaunch, d.delay) for d in made] == [(Record.RELAUNCH_FAILED, RelaunchReason.CRASHED, 10.0)]
    # Positive control: a beat inside the window owes nothing.
    state, _ = policy.on_pid_gone(_beaten(), 100, now=1000.0)
    state, _ = policy.on_tick(state, 1000.0)
    state, _ = policy.on_beat(state, _beat(seq=9))
    assert all(policy.on_tick(state, 1000.0 + n)[1] == [] for n in range(1, 3))


def test_a_supervised_hang_kills_that_pid_relaunches_hung_and_its_exit_is_not_a_second_crash():
    state, _ = policy.on_tick(_beaten(), 1000.0)
    wall, made = 1000.0, []
    for _ in range(45):
        wall += 1.0
        state, decisions = policy.on_tick(state, wall)
        made += decisions
    assert [(d.record, d.kill_pid, d.relaunch, d.delay) for d in made] == [(Record.HUNG, 100, RelaunchReason.HUNG, 2.0)]
    assert policy.on_pid_gone(state, 100, now=wall)[1] == []


@pytest.mark.parametrize("beat", [
    _beat(LauncherState.QUITTING),
    _beat(LauncherState.CLOSING_FOR_GAME),
    _beat(supervise=False),
    _beat(LauncherState.SUSPENDED, game={"session_id": "s1"}),  # waits for the game watch (G1)
])
def test_rows_that_never_relaunch(beat):
    state = policy.on_beat(SupervisionState(bound=True, watched_pid=100), beat)[0]
    assert all(d.relaunch is None for d in policy.on_pid_gone(state, 100, now=1.0)[1])


def test_a_game_ended_relaunch_reason_exists_but_the_budget_only_counts_what_it_spent():
    state, _ = _crash(_beaten(), 1000.0)
    assert state.relaunches == (1000.0,)
    assert RelaunchReason.GAME_ENDED.value == "game_ended"


def test_the_restart_limit_word_is_a_serve_end_reason():
    from agent_runtime.serve_process.end_reason import EndReason

    assert policy.END_LAUNCHER_RESTART_LIMIT == EndReason.LAUNCHER_RESTART_LIMIT


# ── the wiring ───────────────────────────────────────────────────────────────


class _Relauncher:
    def __init__(self, *, same: bool = True, environ: dict | None = None) -> None:
        self.same, self.spawned, self.killed, self.environs = same, [], [], []
        self.environ = {"LAUNCHER_OWN": "1"} if environ is None else environ
        self.spawn_done = threading.Event()

    def same_executable(self, pid, executable):
        return self.same

    def signin(self):
        return "s1"

    def environment(self, pid):
        return self.environ or None

    def kill(self, pid, create_time):
        self.killed.append(pid)
        return True

    def spawn(self, argv, environ):
        self.spawned.append(list(argv))
        self.environs.append(dict(environ))
        self.spawn_done.set()
        return SimpleNamespace(pid=4242, poll=lambda: 1)


class _Effects:
    def __init__(self, *, may: bool = True) -> None:
        self.may, self.drained = may, []

    def note_end(self, word):
        pass

    def drain(self, word, pid):
        self.drained.append(word)

    def may_relaunch(self):
        return self.may


def _watchdog(relauncher, effects, *, clock=lambda: 1000.0, parent_pid: int | None = None,
              service: bool = False) -> LauncherWatchdog:
    return LauncherWatchdog(parent_pid=parent_pid, effects=effects, tick_seconds=3600.0, clock=clock,
                            relauncher=relauncher, service=service, poll_seconds=3600.0)


def test_a_beat_whose_executable_is_not_its_pids_file_supervises_nothing(monkeypatch, caplog):
    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))
    for same, expect_spawn in ((False, False), (True, True)):  # the True row is the positive control
        relauncher, effects = _Relauncher(same=same), _Effects()
        watchdog = _watchdog(relauncher, effects)
        try:
            watchdog.beat(_beat(pid=os.getpid(), window_visible=False))
            watchdog._pid_gone(os.getpid())
            assert relauncher.spawn_done.wait(2.0) is expect_spawn
        finally:
            watchdog.stop()
    assert "event=launcher_identity_mismatch" in caplog.text
    assert relauncher.spawned == [["/opt/launcher", "--harness-relaunch=crashed", "--start-hidden"]]


def test_nothing_relaunches_once_the_runtime_is_ending(monkeypatch, caplog):
    import logging

    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))
    relauncher = _Relauncher()
    watchdog = _watchdog(relauncher, _Effects(may=False))
    try:
        with caplog.at_level(logging.INFO, logger="agent_runtime.launcher_supervision.watchdog"):
            watchdog.beat(_beat(pid=os.getpid()))
            watchdog._pid_gone(os.getpid())
            deadline = time.monotonic() + 2.0
            while "event=relaunch_skipped" not in caplog.text and time.monotonic() < deadline:
                time.sleep(0.02)
        assert "event=relaunch_skipped" in caplog.text
        assert relauncher.spawned == []
    finally:
        watchdog.stop()


# RT-RELAUNCH-ENV-FROM-SPAWNER. A serve several launchers share relaunches each one with the environment
# read from ITS pid, never the serve's own (its spawner's). Mutation: make ``_relaunch_environ`` return
# ``dict(os.environ)`` unconditionally -> this reds with the serve's environment.
def test_a_shared_serve_relaunches_a_launcher_with_that_launchers_environment(monkeypatch):
    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))
    monkeypatch.setenv("STAGEC_QA_MCP_OWNER", "the-spawners-lane")
    relauncher = _Relauncher(environ={"STAGEC_QA_MCP_OWNER": "this-launchers-lane"})
    watchdog = _watchdog(relauncher, _Effects())
    try:
        watchdog.beat(_beat(pid=os.getpid()))
        watchdog._pid_gone(os.getpid())
        assert relauncher.spawn_done.wait(2.0)
    finally:
        watchdog.stop()
    assert relauncher.environs == [{"STAGEC_QA_MCP_OWNER": "this-launchers-lane"}]


# An unreadable launcher environment falls back to the serve's own only where the serve's own IS that
# launcher's: the launcher spawned it (``--parent-pid``), or it is a ``--service`` runtime. Otherwise
# nothing spawns. Mutation: drop the ``pid == self._spawner_pid or self._service`` guard -> row 1 spawns.
@pytest.mark.parametrize(("spawner", "service", "spawns"), [(False, False, False), (True, False, True),
                                                             (False, True, True)])
def test_an_unreadable_launcher_environment_relaunches_only_where_the_serves_is_its(monkeypatch, caplog,
                                                                                   spawner, service, spawns):
    import logging

    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))
    monkeypatch.setenv("STAGEC_QA_MCP_OWNER", "the-serves-own")
    relauncher = _Relauncher(environ={})  # unreadable
    watchdog = _watchdog(relauncher, _Effects(), parent_pid=os.getpid() if spawner else None, service=service)
    try:
        with caplog.at_level(logging.INFO, logger="agent_runtime.launcher_supervision.watchdog"):
            watchdog.beat(_beat(pid=os.getpid()))
            watchdog._pid_gone(os.getpid())
            assert relauncher.spawn_done.wait(1.0) is spawns
            if not spawns:
                deadline = time.monotonic() + 2.0
                while "event=relaunch_no_environment" not in caplog.text and time.monotonic() < deadline:
                    time.sleep(0.02)
    finally:
        watchdog.stop()
    if spawns:
        assert [env.get("STAGEC_QA_MCP_OWNER") for env in relauncher.environs] == ["the-serves-own"]
    else:
        assert relauncher.spawned == []
        assert "event=relaunch_no_environment" in caplog.text


# An Eternia that uses no agent opens no link. MUTATION: drop ``_came_up``'s call in ``policy.on_tick`` -> the first three
# red (more starts, and a drain); give the pid no watch -> "never links" reds; count any exit as handed over -> "breaks" reds.
@pytest.mark.parametrize(("code", "then", "starts", "ends"), [
    ("time.sleep(60)", "links", 2, []),  # it links late and crashes: brought back as ever
    ("time.sleep(60)", "never links", 1, ["parent_exited"]),  # its own exit ends the runtime that is bound to it
    ("sys.exit(0)", None, 1, []),  # handed over to one that is open, or closed
    ("sys.exit(3)", None, 3, ["launcher_restart_limit"]),
], ids=["links late", "never links", "handed over", "breaks"])
def test_a_relaunched_eternia_that_only_has_no_link_is_neither_doubled_nor_drained(monkeypatch, code, then, starts, ends):
    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (0.0, 0.0, 0.0))
    monkeypatch.setattr(policy, "RELAUNCH_BEAT_SECONDS", 0.2)
    children = []

    class _Starts(_Relauncher):
        def spawn(self, argv, environ):
            children.append(relaunch.spawn_detached([sys.executable, "-c", f"import sys, time; {code}"], os.environ))
            if then is None:
                children[-1].wait(10)  # it has ended before it is asked, however slowly this machine starts it
            return children[-1]

    def until(holds):
        end = time.monotonic() + 5
        while not holds() and time.monotonic() < end:
            time.sleep(0.01)
        assert holds()

    effects = _Effects()
    first = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    watchdog = LauncherWatchdog(parent_pid=first.pid, effects=effects, tick_seconds=0.02, relauncher=_Starts(),
                                poll_seconds=0.02).start()
    try:
        watchdog.beat(_beat(pid=first.pid))
        first.kill()
        first.wait()
        until(lambda: children and (effects.drained or watchdog.state.relaunch_awaiting is None))
        if then:
            assert (len(children), children[0].poll(), effects.drained) == (1, None, [])
            if then == "links":
                watchdog.beat(_beat(pid=children[0].pid))
            children[0].kill()
        until(lambda: (len(children), effects.drained) == (starts, ends))
        assert len(watchdog.state.relaunches) == starts  # one for each start, none for the missing link
    finally:
        watchdog.stop()
        for child in [first, *children]:
            child.kill()


def test_the_budget_survives_a_harness_restart(monkeypatch):
    monkeypatch.setattr(policy, "BACKOFF_SECONDS", (3600.0, 3600.0, 3600.0))  # never fires in the test
    first = _watchdog(_Relauncher(), _Effects())
    try:
        first.beat(_beat(pid=os.getpid()))
        first._pid_gone(os.getpid())
    finally:
        first.stop()
    stored = json.loads(launcher_supervision_state_path().read_text(encoding="utf-8"))
    assert stored["relaunches"] == [1000.0]
    second = _watchdog(_Relauncher(), _Effects())
    try:
        assert second.state.relaunches == (1000.0,)
    finally:
        second.stop()


# ── real processes ───────────────────────────────────────────────────────────


def _sleeper(*args: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", *args])


def test_identity_is_the_file_not_its_name(tmp_path):
    owner = _sleeper()
    try:
        assert relaunch.same_executable(owner.pid, sys.executable)  # positive control
        impostor = tmp_path / os.path.basename(os.path.realpath(sys.executable))
        impostor.write_bytes(b"not the interpreter")
        assert not relaunch.same_executable(owner.pid, str(impostor))
    finally:
        owner.kill()
        owner.wait(10)


def test_the_hang_kill_takes_the_launcher_and_spares_its_child():
    script = ("import subprocess, sys, time; "
              "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
              "print(c.pid, flush=True); time.sleep(60)")
    launcher = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    child_pid = int(launcher.stdout.readline())
    try:
        import psutil

        assert relaunch.kill_one(launcher.pid, psutil.Process(launcher.pid).create_time())
        launcher.wait(10)
        assert psutil.pid_exists(child_pid) and psutil.Process(child_pid).status() != psutil.STATUS_ZOMBIE
        assert not relaunch.kill_one(child_pid, 1.0), "a creation time that is not the watched one is refused"
    finally:
        try:
            os.kill(child_pid, 9)
        except OSError:
            pass


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in launcher is a POSIX script")
def test_a_real_spawn_carries_the_relaunch_flag_and_no_hermes_env(tmp_path, monkeypatch):
    out = tmp_path / "argv.json"
    launcher = tmp_path / "launcher"
    launcher.write_text(f"#!{shutil.which('sh') or '/bin/sh'}\n"
                        f"{sys.executable} -c 'import json, os, sys; json.dump([sys.argv[1:], "
                        f"sorted(k for k in os.environ if k.startswith(\"HERMES_\"))], open(\"{out}\", \"w\"))' \"$@\"\n")
    launcher.chmod(0o755)
    # The suite's child fence (tests/_fixtures/child_lazy_install_fence.py, v0.23.6) adds the parent's
    # lazy-install kill-switch to every rebuilt child env; lifted here so the child sees only what
    # relaunch_env hands it (the stand-in installs nothing).
    monkeypatch.delenv("HERMES_DISABLE_LAZY_INSTALLS", raising=False)
    started = relaunch.spawn_detached(relaunch.relaunch_argv(str(launcher), "crashed", start_hidden=True),
                                      {**os.environ, "HERMES_HOME": str(tmp_path)})
    assert started
    deadline = time.monotonic() + 10
    while not out.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    argv, hermes_keys = json.loads(out.read_text(encoding="utf-8"))
    assert argv == ["--harness-relaunch=crashed", "--start-hidden"]
    assert hermes_keys == []


# RT-RELAUNCH-GAME-ENDED-SHOWN. Positive control: a hidden crash relaunch keeps the flag; the same
# hidden beat relaunched ``game_ended`` drops it. Mutation: drop the reason guard -> the second reds.
@pytest.mark.parametrize(("reason", "hidden_flag"), [("crashed", True), ("hung", True), ("game_ended", False)])
def test_a_hidden_beat_starts_hidden_except_after_a_game(reason, hidden_flag):
    argv = relaunch.relaunch_argv("/opt/launcher", reason, start_hidden=True)
    assert argv[:2] == ["/opt/launcher", f"--harness-relaunch={reason}"]
    assert (relaunch.START_HIDDEN_FLAG in argv) is hidden_flag
    assert relaunch.START_HIDDEN_FLAG not in relaunch.relaunch_argv("/opt/launcher", reason, start_hidden=False)


def test_an_administrators_hermes_and_an_ordinary_one_name_the_same_sign_in(monkeypatch):
    split = {"ordinary": (30, "admin", 3), "admin": (20, "ordinary", 2), "unsplit": (30, None, 1)}
    readable = True

    def information(token, what):
        own, linked, kind = split[token]
        if what == "linked" and not readable:
            raise OSError("denied")
        return {"statistics": {"AuthenticationId": own}, "linked": linked, "kind": kind}[what]

    def signin(token):
        monkeypatch.setitem(sys.modules, "win32security", SimpleNamespace(
            TOKEN_QUERY=8, TokenStatistics="statistics", TokenLinkedToken="linked", TokenElevationType="kind",
            TokenElevationTypeDefault=1, OpenProcessToken=lambda process, access: token,
            GetTokenInformation=information))
        return relaunch.signin()

    monkeypatch.setitem(sys.modules, "win32api", SimpleNamespace(GetCurrentProcess=lambda: -1))
    monkeypatch.setattr(sys, "platform", "win32")
    assert signin("ordinary") == signin("admin") == "20:30"
    assert signin("unsplit") == "30"
    readable = False
    assert (signin("ordinary"), signin("unsplit")) == (None, "30")


def test_the_sign_in_is_the_same_for_every_hermes_of_it():
    if sys.platform != "win32":
        pytest.skip("asks loginctl or the console's login record, which a build machine may not have")
    other = subprocess.run([sys.executable, "-c", "from agent_runtime.launcher_supervision import relaunch; "
                            "print(relaunch.signin())"], capture_output=True, text=True, timeout=20)
    assert relaunch.signin() and other.stdout.strip() == relaunch.signin()


def test_a_launchers_environment_is_read_from_its_pid():
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             env={**os.environ, "STAGEC_QA_MCP_OWNER": "lane-b"})
    try:
        deadline = time.monotonic() + 10
        environ = relaunch.launcher_environ(owner.pid)
        while (environ or {}).get("STAGEC_QA_MCP_OWNER") != "lane-b" and time.monotonic() < deadline:
            time.sleep(0.05)
            environ = relaunch.launcher_environ(owner.pid)
        assert environ is not None and environ["STAGEC_QA_MCP_OWNER"] == "lane-b"
    finally:
        owner.kill()
        owner.wait(10)
    assert relaunch.launcher_environ(owner.pid) is None, "a gone pid is unreadable"
