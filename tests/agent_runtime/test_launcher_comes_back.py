"""Eternia comes back after the game it closed for, and stays closed after a Quit.

Row ``RT-FU-ETERNIA-COMES-BACK-AFTER-YOUR-GAME-AND-STAYS-CLOSED-AFTER-YOU-QUIT``; manual:
``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher. Every case drives the
watchdog a serve owns: beats in, games and processes ending, a Hermes restart, and what is started out.
"""

from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace

import pytest

from agent_runtime.launcher_supervision import (
    GameWatcher, LauncherBeat, LauncherState, LauncherWatchdog, ProcessProbe, ack, launcher_quit_note_path,
    launcher_supervision_state_path, pending, policy,
)
from agent_runtime.vocabulary import parent_watch

ME = os.getpid()
SUSPENDED, CLOSING, QUITTING, RUNNING = (LauncherState.SUSPENDED, LauncherState.CLOSING_FOR_GAME,
                                         LauncherState.QUITTING, LauncherState.RUNNING)
BACK = "--harness-relaunch=game_ended"
CRASHED = "--harness-relaunch=crashed"


class _Probe(ProcessProbe):
    """The games running now, by session id."""

    def __init__(self) -> None:
        self.running_games: set[str] = set()

    def create_time(self, pid):
        return None

    def running(self, record):
        return record.session_id in self.running_games


class _Relauncher:
    def __init__(self) -> None:
        self.started: list[list[str]] = []

    def same_executable(self, pid, executable):
        return True

    def environment(self, pid):
        return {"OWN": "1"}

    def kill(self, pid, create_time):
        return True

    works, session = True, "this sign-in"

    def signin(self):
        return self.session

    def spawn(self, argv, environ):
        self.started.append(argv[1:])
        return SimpleNamespace(pid=4242, poll=lambda: 1) if self.works else None


class _Effects:
    ending = False

    def note_end(self, word):
        pass

    def drain(self, word, pid):
        pass

    def may_relaunch(self):
        return not self.ending


class _Timer:
    """``threading.Timer`` run at once, so a scheduled relaunch is a fact when the call returns; ``held`` keeps
    them waiting instead."""

    held: list | None = None

    def __init__(self, delay, function, args=()):
        self._run = lambda: function(*args)

    def start(self):
        self._run() if _Timer.held is None else _Timer.held.append(self._run)


class _Watch:
    """The parent watch; a case ends Eternia's process itself (``eternia_exits``)."""

    def disarm(self):
        pass


class _Desk:
    """One PC: its games, Eternia's process, and the Hermes of the moment."""

    def __init__(self, monkeypatch) -> None:
        self._patch, self.now, self._seq = monkeypatch, 1000.0, 0
        self.probe, self.relauncher, self.effects = _Probe(), _Relauncher(), _Effects()
        monkeypatch.setattr("agent_runtime.launcher_supervision.watchdog.threading.Timer", _Timer)
        monkeypatch.setattr(parent_watch, "start_parent_watch", lambda *args, **kwargs: _Watch())
        self.hermes = self._boot()

    def _boot(self) -> LauncherWatchdog:
        self.games = GameWatcher(on_ended=lambda record, still: self.hermes._game_ended(record, still),
                                 probe=self.probe, clock=lambda: self.now, poll_seconds=3600.0)
        self.hermes = LauncherWatchdog(parent_pid=None, effects=self.effects, tick_seconds=3600.0,
                                       clock=lambda: self.now, relauncher=self.relauncher, service=True,
                                       game_watcher=self.games, poll_seconds=3600.0)
        return self.hermes.start()

    def beat(self, state, game=None, *, pid=ME, seq=None) -> bool:
        self._seq = self._seq + 1 if seq is None else seq
        handed = None if game is None else {"session_id": game, "canonical_game_id": game, "install_dir": f"/g/{game}"}
        return self.hermes.beat(LauncherBeat(seq=self._seq, pid=pid, state=state, window_visible=state is RUNNING,
                                             executable="/opt/eternia", build=None, supervise=True, game=handed))

    def play(self, *games) -> None:
        for game in games:
            self.probe.running_games.add(game)
            assert self.beat(SUSPENDED, game) is True

    def end_game(self, game) -> None:
        self.probe.running_games.discard(game)
        for _ in range(2):
            self.now += policy.HANG_SECONDS + 20
            self.games.poll_once()

    def eternia_exits(self) -> None:
        self._patch.setattr(parent_watch, "process_create_time", lambda pid: None)
        self.hermes._pid_gone(ME)

    def left_quit(self, *, pid=ME, **changed) -> None:
        """Eternia was quit while no link stood."""
        path = launcher_quit_note_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 1, "pid": pid, "executable": "/opt/eternia", "at": time.time(), **changed}),
                        encoding="utf-8")

    def awake_seconds(self, seconds) -> None:
        for _ in range(seconds):
            self.now += 1
            self.hermes._tick_once()

    def restart_hermes(self, *, eternia_gone=False) -> None:
        self.hermes.stop()
        if eternia_gone:
            self._patch.setattr(parent_watch, "process_create_time", lambda pid: None)
        self._boot()

    @property
    def started(self) -> list[list[str]]:
        return self.relauncher.started


@pytest.fixture
def desk(monkeypatch):
    made = _Desk(monkeypatch)
    yield made
    made.hermes.stop()


def _spend_the_budget(desk) -> None:
    launcher_supervision_state_path().parent.mkdir(parents=True, exist_ok=True)
    launcher_supervision_state_path().write_text(json.dumps({"version": 1, "relaunches": [990.0, 991.0, 992.0]}),
                                                 encoding="utf-8")
    desk.restart_hermes()


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("last_message_lost", [False, True])
def test_eternia_comes_back_after_the_game_and_never_needs_the_crash_budget(desk, restart, last_message_lost):
    _spend_the_budget(desk)
    desk.play("A")
    if not last_message_lost:
        desk.beat(CLOSING, "A")
    desk.eternia_exits()
    if restart:
        desk.restart_hermes()
    assert desk.started == []
    desk.now += 60
    desk.end_game("A")
    assert desk.started == [[BACK]]
    assert desk.hermes.state.relaunches == (990.0, 991.0, 992.0)


@pytest.mark.parametrize("restart", [False, True])
def test_a_game_that_ends_before_eternias_process_still_brings_it_back(desk, restart):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.end_game("A")
    assert desk.beat(CLOSING, "A") is False  # the last timed beat, about a game that is over
    assert desk.started == []
    if restart:
        desk.restart_hermes()
        assert desk.started == [], "Eternia's process is still there"
    desk.eternia_exits()
    assert desk.started == [[BACK]]


def test_everything_ending_while_hermes_is_down_brings_eternia_back_once(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.probe.running_games.clear()
    desk.restart_hermes(eternia_gone=True)
    assert desk.started == [[BACK]]
    desk.restart_hermes()
    assert desk.started == [[BACK]]


def test_a_hermes_that_is_stopping_leaves_the_return_to_the_next_one(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.effects.ending = True
    desk.end_game("A")
    assert desk.started == []
    desk.effects.ending = False
    desk.restart_hermes()
    assert desk.started == [[BACK]]


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("late", [None, SUSPENDED, CLOSING, RUNNING])
def test_quit_is_final_for_that_process(desk, restart, late):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.beat(QUITTING, seq=50)
    if restart:
        desk.restart_hermes()
    if late is not None:
        assert desk.beat(late, None if late is RUNNING else "A", seq=9) is False
    desk.eternia_exits()
    if restart:
        desk.restart_hermes()
    desk.end_game("A")
    assert desk.started == []
    assert [(row["session_id"], row["outcome"]) for row in pending(desk.now)] == [("A", "exited")]


def test_a_new_eternia_with_the_old_ones_process_number_is_not_the_one_that_quit(desk, monkeypatch):
    desk.beat(QUITTING)
    created = parent_watch.process_create_time(ME)
    monkeypatch.setattr(parent_watch, "process_create_time", lambda pid: created + 60)
    desk.beat(RUNNING, seq=0)
    desk.eternia_exits()
    assert desk.started == [[CRASHED]]


@pytest.mark.parametrize("restart", [False, True])
def test_a_bot_that_stopped_with_eternia_answers_again_once_eternia_is_opened(desk, monkeypatch, restart):
    from agent_runtime.messaging.platforms import bots
    from agent_runtime.serve.lifecycle.eternia_open import eternia_is_open

    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: True)
    bots.change_switches("mine", {"on": True, "keep_answering": False})

    def answers():
        return bots.answers({"client_scope": "mine"}, eternia_is_open)

    desk.beat(RUNNING)
    assert answers()
    desk.beat(QUITTING)
    desk.hermes._pid_gone(ME)
    if restart:
        desk.restart_hermes()
    assert not answers()
    desk.beat(RUNNING, pid=os.getppid())  # the next window, at the same Hermes or at one started since
    assert answers()
    desk.beat(QUITTING, pid=os.getppid())
    assert not answers()


def test_eternia_is_told_whether_a_bot_is_on(desk):
    """Eternia starts this service for a bot, and reads whether there is one from this file while nothing runs here."""
    from agent_runtime.install_roots import store_root
    from agent_runtime.messaging.platforms import bots
    from agent_runtime.messaging.platforms.models import Platform

    def told():
        return json.loads((store_root() / bots.BOTS_ON_FILE).read_text(encoding="utf-8"))

    bots.change_switches("mine", {"on": True})
    assert told() == {"on": False}  # switched on, with no bot yet
    bots.change_bot("neko", Platform.TELEGRAM, lambda bot: bot.update(client_scope="mine"), make=True)
    assert told() == {"on": True}
    bots.change_switches("mine", {"on": False})
    assert told() == {"on": False}
    bots.change_switches("mine", {"on": True})
    bots.remove_bot("neko", Platform.TELEGRAM)
    assert told() == {"on": False}


@pytest.mark.parametrize("restart", [False, True])
def test_a_bot_stops_with_an_eternia_that_went_without_a_quit(desk, monkeypatch, restart):
    """Killed, or crashed in a build that is not brought back: nothing told Hermes, its process is just gone."""
    from agent_runtime.serve.lifecycle.eternia_open import eternia_is_open

    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: True)
    gone, started = set(), parent_watch.process_create_time
    monkeypatch.setattr(parent_watch, "process_create_time", lambda pid: None if pid in gone else started(pid))
    assert eternia_is_open()  # an Eternia that never told its process is judged by its Hermes alone
    desk.beat(RUNNING)
    assert eternia_is_open()
    gone.add(ME)
    # MUTATION: believe the file alone and the bots of a killed Eternia answer on.
    assert not eternia_is_open()
    if restart:
        desk.restart_hermes()
        assert not eternia_is_open()
    # The next window is another process, with no Quit in between. MUTATION: save after a Quit alone and it stays closed.
    desk.beat(RUNNING, pid=os.getppid())
    assert eternia_is_open()


def test_a_bot_answers_on_while_eternia_is_closed_for_a_game(desk, monkeypatch):
    from agent_runtime.serve.lifecycle.eternia_open import eternia_is_open

    monkeypatch.setattr("agent_runtime.serve.registry.serve_listing.another_serve_is_live", lambda _root: True)
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    # MUTATION: ask for the process alone and the bots go silent for as long as the person plays.
    assert eternia_is_open()


def test_a_counter_that_starts_again_in_a_live_eternia_is_still_heard(desk):
    desk.beat(RUNNING, seq=500)
    desk.play("A")
    desk.beat(RUNNING, seq=0)  # awake again: the close was called off
    desk.end_game("A")
    desk.eternia_exits()
    assert desk.started == [[CRASHED]]


def test_a_refused_game_does_not_take_back_the_return_the_watched_one_is_owed(desk):
    desk.play("A")
    assert desk.beat(CLOSING, "B") is False
    desk.eternia_exits()
    desk.end_game("A")
    assert desk.started == [[BACK]]


def test_a_refused_game_owes_nothing_so_a_crash_over_it_waits_and_spends_the_budget(desk):
    desk.play("A")
    desk.beat(RUNNING)
    assert desk.beat(CLOSING, "B") is False
    desk.eternia_exits()
    assert desk.started == []
    desk.end_game("A")
    assert desk.started == [[CRASHED, "--start-hidden"]]
    assert len(desk.hermes.state.relaunches) == 1


@pytest.mark.parametrize("unwritable", ["state.json", "A.json"])
def test_what_could_not_be_written_is_not_promised_and_is_tried_again(desk, monkeypatch, unwritable):
    from agent_runtime.launcher_supervision import game_watch
    from agent_runtime.launcher_supervision import watchdog

    real = game_watch.write_json_atomic

    def full_disk(path, value):
        if path.name == unwritable:
            raise OSError("disk full")
        real(path, value)

    desk.probe.running_games.add("A")
    with monkeypatch.context() as patch:
        for module in (game_watch, watchdog):
            patch.setattr(module, "write_json_atomic", full_disk)
        assert desk.beat(SUSPENDED, "A") is False
        assert desk.beat(SUSPENDED, "A") is False
    assert desk.beat(SUSPENDED, "A") is True


def test_a_returned_eternia_quit_before_its_first_beat_is_not_started_again(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.end_game("A")
    desk.awake_seconds(int(policy.RELAUNCH_BEAT_SECONDS) + 5)
    assert desk.started == [[BACK]]


def test_a_crash_while_suspending_over_a_game_that_is_over_spends_the_budget_until_it_is_gone(desk):
    desk.play("A")
    desk.beat(RUNNING)
    desk.end_game("A")
    for pid in range(ME + 1, ME + 7):  # each new Eternia still thinks the game runs
        desk.beat(SUSPENDED, "A", pid=pid)
        desk.hermes._pid_gone(pid)
    assert desk.started == [[CRASHED, "--start-hidden"]] * policy.RESTART_LIMIT


@pytest.mark.parametrize("signed_in_again", [False, True])
@pytest.mark.parametrize("game_runs", [False, True])
def test_a_return_is_dropped_by_a_sign_out_and_kept_by_a_hermes_restart(desk, signed_in_again, game_runs):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    if signed_in_again:
        desk.relauncher.session = "the next sign-in"
    if not game_runs:
        desk.probe.running_games.clear()
    desk.restart_hermes()
    desk.restart_hermes()
    if game_runs:
        desk.end_game("A")
    assert desk.started == ([] if signed_in_again else [[BACK]])
    assert [row["session_id"] for row in pending(desk.now)] == ["A"]


def test_a_hermes_that_outlives_the_sign_out_starts_nothing(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.relauncher.session = "nobody"
    desk.end_game("A")
    desk.relauncher.session = "the next sign-in"
    desk.restart_hermes()
    assert desk.started == []


def test_a_sign_out_ends_the_retries_of_a_return_that_could_not_start(desk):
    desk.relauncher.works = False
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.end_game("A")
    desk.relauncher.session = "nobody"
    desk.awake_seconds(400)
    assert desk.started == [[BACK]]
    assert len(desk.hermes.state.relaunches) == 1  # and Hermes is not ended for a spent budget


def test_closing_for_a_game_that_has_just_ended_still_comes_back(desk):
    desk.play("A")
    desk.beat(RUNNING)
    desk.end_game("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    assert desk.started == [[BACK]]


def test_a_sign_in_that_cannot_be_read_brings_nothing_back_after_a_restart(desk):
    desk.relauncher.session = None
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.restart_hermes()
    desk.end_game("A")
    assert desk.started == []


@pytest.mark.parametrize("restart", [False, True])
def test_a_return_that_could_not_start_stays_owed_and_its_retries_are_bounded(desk, restart):
    desk.relauncher.works = False
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.end_game("A")
    assert desk.started == [[BACK]]
    if restart:
        desk.relauncher.works = True
        desk.restart_hermes()
        assert desk.started == [[BACK], [BACK]]
        return
    desk.awake_seconds(400)
    assert desk.started == [[BACK]] * (1 + policy.RESTART_LIMIT)
    desk.restart_hermes()
    assert desk.started == [[BACK]] * (1 + policy.RESTART_LIMIT)


@pytest.mark.parametrize("acked", [False, True])
@pytest.mark.parametrize("restart", [False, True])
def test_a_session_that_ended_is_never_watched_again(desk, acked, restart):
    desk.play("A")
    desk.end_game("A")
    if acked:
        assert ack(["A"]) == ["A"]
    if restart:
        desk.restart_hermes()
    desk.probe.running_games.add("A")  # something in its folder runs again
    assert desk.beat(SUSPENDED, "A") is False
    assert not desk.games.watching
    assert [row["outcome"] for row in pending(desk.now)] == ([] if acked else ["exited"])


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("order", ["AB", "BA"])
def test_two_games_are_both_handed_over_and_eternia_waits_for_both(desk, restart, order):
    desk.play("A", "B")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    if restart:
        desk.restart_hermes()
    desk.end_game(order[0])
    if restart:
        desk.restart_hermes()
    assert desk.started == []
    desk.end_game(order[1])
    assert desk.started == [[BACK]]
    assert [(row["session_id"], row["outcome"]) for row in pending(desk.now)] == [("A", "exited"), ("B", "exited")]
    assert ack(["A", "B"]) == ["A", "B"]
    assert pending(desk.now) == []


def test_an_eternia_opened_and_quit_meanwhile_is_not_started_again(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.beat(RUNNING, pid=ME + 1)
    desk.beat(QUITTING, pid=ME + 1)
    desk.hermes._pid_gone(ME + 1)
    desk.end_game("A")
    assert desk.started == []


def test_an_eternia_opened_and_quit_during_the_wait_after_a_crash_stays_closed(desk, monkeypatch):
    desk.beat(RUNNING)
    with monkeypatch.context() as patch:
        patch.setattr(_Timer, "held", [])
        desk.eternia_exits()
        desk.beat(RUNNING, pid=ME + 1)
        desk.beat(QUITTING, pid=ME + 1)
        desk.hermes._pid_gone(ME + 1)
        (wait_over,) = _Timer.held
    wait_over()
    assert desk.started == []


def test_files_of_an_older_hermes_start_nothing_and_keep_the_play_session(desk):
    desk.play("A")
    record = launcher_supervision_state_path().parent / "games" / "A.json"
    old = {**json.loads(record.read_text(encoding="utf-8")),
           "launcher": {"pid": ME, "executable": "/opt/eternia", "window_visible": False, "supervise": True}}
    desk.hermes.stop()
    record.write_text(json.dumps(old), encoding="utf-8")
    launcher_supervision_state_path().write_text(json.dumps({"version": 1, "relaunches": []}), encoding="utf-8")
    desk.restart_hermes(eternia_gone=True)
    desk.end_game("A")
    assert desk.started == []
    assert [row["session_id"] for row in pending(desk.now)] == ["A"]


@pytest.mark.parametrize("hermes", ["stays", "restarts", "is down"])
@pytest.mark.parametrize("over_a_game", [False, True])
def test_a_quit_hermes_could_not_hear_is_final(desk, hermes, over_a_game):
    if over_a_game:
        desk.play("A")
    else:
        desk.beat(RUNNING)
    desk.left_quit()
    if hermes == "is down":
        desk.restart_hermes(eternia_gone=True)
    else:
        desk.eternia_exits()
    if hermes == "restarts":
        desk.restart_hermes()
    if over_a_game:
        desk.end_game("A")
    assert desk.started == [] and desk.hermes.state.relaunches == ()
    assert not launcher_quit_note_path().exists()
    # The next Eternia is watched as ever.
    desk.beat(RUNNING, pid=ME + 1)
    desk.hermes._pid_gone(ME + 1)
    assert desk.started == [[CRASHED]]


@pytest.mark.parametrize("quit_it", [False, True])
def test_an_eternia_quit_before_its_first_beat_after_a_crash_is_not_started_again(desk, quit_it):
    desk.beat(RUNNING)
    desk.eternia_exits()
    if quit_it:
        desk.left_quit(pid=ME + 1)
    desk.awake_seconds(int(policy.RELAUNCH_BEAT_SECONDS) + 5)
    assert desk.started == [[CRASHED]] * (1 if quit_it else 2)
    assert len(desk.hermes.state.relaunches) == len(desk.started)


def test_an_eternia_opened_during_the_game_and_quit_unheard_does_not_come_back(desk):
    desk.play("A")
    desk.beat(CLOSING, "A")
    desk.eternia_exits()
    desk.left_quit(pid=ME + 1)
    desk.end_game("A")
    assert desk.started == []


@pytest.mark.parametrize("note", [{"at": 1.0}, {"executable": "/opt/other"}, {"pid": ME + 1}, {"pid": "x"}, {"at": None}])
def test_a_note_that_is_not_about_this_quit_changes_nothing_and_goes(desk, note):
    desk.beat(RUNNING)
    desk.left_quit(**note)
    desk.eternia_exits()
    assert desk.started == [[CRASHED]]
    assert not launcher_quit_note_path().exists()


def test_a_note_that_cannot_be_read_or_removed_stops_nothing(desk):
    desk.beat(RUNNING)
    launcher_quit_note_path().mkdir(parents=True)
    desk.eternia_exits()
    assert desk.started == [[CRASHED]]
