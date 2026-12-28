"""The wiring: one parent watch re-targeted per beat, the beat clock, and the receipts.

The serve owns one :class:`LauncherWatchdog` (``agent_runtime/serve_process/launcher_supervision.py``)
and feeds it beats and connection closes; the watchdog feeds :mod:`.policy` those plus pid exits and
clock ticks, and carries out each decision through the serve's :class:`SupervisionEffects` and the
:class:`~.relaunch.Relauncher`. Every decision logs ONE ``launcher_supervision`` receipt line
(decision 2 of the plan), and so does every relaunch, skipped relaunch and refused identity.

W2 adds three things here: a supervised beat is fed to the table only once its ``executable`` is the
file its pid runs (decision 8 — otherwise ``launcher_identity_mismatch``, answered and ignored); a
relaunch fires on a timer after its backoff and only while the serve is not ending (decision 9 —
:meth:`SupervisionEffects.may_relaunch`); and the budget is persisted to
``launcher_supervision_state_path()`` so a harness restart does not reset it (decision 10).

G1 adds the game watch (:mod:`.game_watch`): a supervised, verified beat carrying a ``game`` on a
``--service`` runtime (§2 clarification 3) is handed to the :class:`~.game_watch.GameWatcher`, and the
beat's ``watching`` answer is whether that game is now watched; the game's end is fed to the table
(:func:`.policy.on_game_ended`), and :meth:`LauncherWatchdog.start` resumes the records a previous
harness left on disk (decision 15).

The owed return and the Quit (:mod:`.policy`) are in the same state file before the beat that changed them is
answered: what could not be written is answered ``watching: false``. A booting ``--service`` harness reads
both: it watches the owed process again when it still runs, else brings it back once its games are over.
A return belongs to the sign-in it was made in (:func:`.relaunch.signin`): in another one it is dropped.

A Quit made while no link stood is a file Eternia left (:func:`.policy.on_quit_note`). It is read wherever Eternia may be
brought back, before that is decided, and deleted once it counted or proved to be about something else.

A relaunch runs with the environment of the launcher it replaces (row ``RT-RELAUNCH-ENV-FROM-SPAWNER``),
chosen by :meth:`LauncherWatchdog._relaunch_environ`: the one read from that launcher's pid when its
identity was verified; else the serve's own when that launcher is the serve's ``--parent-pid`` (the serve
inherited it) or the serve is a ``--service`` runtime no launcher spawned (decision 8's default, which a
resumed game watch needs); else nothing is spawned (``relaunch_no_environment``) — a serve several
launchers share never hands one of them its spawner's environment.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any, Protocol

from agent_runtime.vocabulary import parent_watch
from agent_runtime.launcher_supervision.locations import launcher_quit_note_path, launcher_supervision_state_path
from agent_runtime.vocabulary import read_json_dict, write_json_atomic
from agent_runtime.launcher_supervision import policy
from agent_runtime.launcher_supervision.contract import Handed, LauncherBeat, parse_beat, parse_quit_note
from agent_runtime.launcher_supervision.game_watch import GameRecord, GameWatcher
from agent_runtime.launcher_supervision.policy import TICK_SECONDS, Decision, RelaunchReason, SupervisionState
from agent_runtime.launcher_supervision.relaunch import Relauncher, relaunch_argv

__layer__ = "lanes"

__all__ = ["RECEIPT", "LauncherWatchdog", "SupervisionEffects"]

logger = logging.getLogger(__name__)

#: The receipt line, one per decision.
RECEIPT = "launcher_supervision event=%s pid=%s launcher_state=%s drain=%s note_end=%s"
#: One per relaunch carried out or skipped, and per beat refused for its identity.
RELAUNCH_RECEIPT = "launcher_supervision event=%s reason=%s pid=%s new_pid=%s delay=%s"


class SupervisionEffects(Protocol):
    def note_end(self, word: str) -> None: ...

    def drain(self, word: str, pid: int | None) -> None: ...

    def may_relaunch(self) -> bool:
        """``False`` once anything is ending this runtime (a drain, a stop, the OS logging off)."""
        ...


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _load_state(parent_pid: int | None, *, service: bool, signin: Callable[[], str | None]) -> SupervisionState:
    """What the last harness left: the budget, the process that quit and, for a service, the return owed in
    this sign-in. A file without one of them owes and forbids nothing."""
    state = SupervisionState(bound=parent_pid is not None, watched_pid=parent_pid)
    try:
        raw = json.loads(launcher_supervision_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return state
    if not isinstance(raw, dict):
        return state
    spent, gone, beat = raw.get("relaunches"), raw.get("quit"), raw.get("last_beat")
    if isinstance(spent, list):
        state = replace(state, relaunches=tuple(at for at in map(_number, spent) if at is not None))
    if isinstance(gone, dict) and isinstance(gone.get("pid"), int):
        state = replace(state, quit=(gone["pid"], _number(gone.get("created"))))
    if not service or parent_pid is not None or raw.get("owed_return") not in list(RelaunchReason):
        return state
    parsed = parse_beat({**beat, "seq": 0}) if isinstance(beat, dict) else None
    if not isinstance(parsed, LauncherBeat) or raw.get("signin") is None or raw["signin"] != signin():
        return state
    created, running = _number(beat.get("created")), parent_watch.process_create_time(parsed.pid)
    alive = None not in (created, running) and policy.same_process((parsed.pid, created), (parsed.pid, running))
    return replace(state, last_beat=parsed, created=created, owed=RelaunchReason(raw["owed_return"]),
                   watched_pid=parsed.pid if alive else None)


def _facts(state: SupervisionState) -> tuple[Any, ...]:
    """What must be on disk before a beat is answered: who quit, whether another Eternia was opened since, and who is
    owed which return."""
    beat = state.last_beat
    # The agents' bots read from the file whether Eternia is open (``owner_start.eternia_is_open``).
    # MUTATION: leave ``opened`` out and test_a_bot_that_stopped_with_eternia_answers_again reddens.
    opened = state.quit is not None and beat is not None and not policy.same_process(
        state.quit, (beat.pid, state.created))
    return state.quit, opened, state.owed, state.owed and (beat.pid, state.created)


class LauncherWatchdog:
    """Owns the supervision state; every mutation goes through :mod:`.policy` under one lock."""

    def __init__(self, *, parent_pid: int | None, effects: SupervisionEffects,
                 tick_seconds: float = TICK_SECONDS, clock: Callable[[], float] = time.time,
                 poll_seconds: float | None = None, relauncher: Relauncher | None = None,
                 service: bool = False, game_watcher: GameWatcher | None = None) -> None:
        self._lock = threading.Lock()
        self._persist_lock = threading.Lock()
        self._spawn_lock = threading.Lock()
        self._effects = effects
        self._relauncher = relauncher or Relauncher()
        self._state = _load_state(parent_pid, service=service, signin=self._relauncher.signin)
        self._saved = _facts(self._state)
        #: The sign-in the last verified launcher, or the one owed a return, runs in.
        self._signin = self._relauncher.signin() if self._state.owed else None
        self._create_times: dict[int, float | None] = {}
        self._verified: tuple[int, str] | None = None
        #: The verified launcher's pid and the environment read from it then (``None``: unreadable).
        self._launcher_environ: tuple[int, dict[str, str] | None] | None = None
        self._spawner_pid = parent_pid
        #: The launcher this runtime started last: its handle, so a reused pid is never taken for it.
        self._started: Any = None
        self._tick_seconds = tick_seconds
        self._clock = clock
        self._poll_seconds = poll_seconds
        self._watch: Any = None
        self._beat_connection: Any = None
        self._stopped = threading.Event()
        self._ticker: threading.Thread | None = None
        self._service = service
        self._games = game_watcher or GameWatcher(on_ended=self._game_ended, clock=clock)

    @property
    def state(self) -> SupervisionState:
        with self._lock:
            return self._state

    def start(self) -> LauncherWatchdog:
        """Go on with the games a previous harness watched, and arm the initial watch on ``--parent-pid`` or on
        the launcher a return is owed to (nothing without either until a beat names a pid)."""
        if self._service:
            self._games.resume()
        self._hear_left_quit()
        state = self.state
        if state.watched_pid is not None:
            self._arm(state.watched_pid)
        elif state.owed is not None:
            self._later(policy.BOOT_BEAT_SECONDS, self._boot_wait_over)
        return self

    def _watch_game(self, beat: LauncherBeat) -> Handed:
        """Hand a verified, supervised beat's ``game`` to the watcher (service runtimes only)."""
        if beat.game is None or not beat.supervise or not self._service:
            return Handed.REFUSED
        handed = self._games.handed(beat.game)
        if handed is Handed.WATCHED:
            from agent_runtime.launcher_supervision.play_sessions import prune

            prune(self._clock())  # decision 17: the store's cap holds as records arrive
        return handed

    def _boot_wait_over(self) -> None:
        if self._stopped.is_set():
            return
        self._hear_left_quit()
        with self._lock:
            self._state, decisions = policy.on_boot_wait_over(self._state, now=self._clock(),
                                                              games_watched=self._games.watching)
        self._apply(decisions)

    def _hear_left_quit(self) -> None:
        path = launcher_quit_note_path()
        if not path.is_file():
            return
        note, counts = parse_quit_note(read_json_dict(path)), False
        if note is not None:
            with self._lock:
                self._state, counts = policy.on_quit_note(self._state, note)
        logger.info("launcher_supervision event=%s pid=%s", "quit_note" if counts else "quit_note_dropped",
                    note.pid if note else "-")
        if not counts or self._save_facts():  # what was not saved is heard again after a restart
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)

    def _game_ended(self, record: GameRecord, still_watched: bool) -> None:
        self._hear_left_quit()
        with self._lock:
            self._state, decisions = policy.on_game_ended(self._state, now=self._clock(),
                                                          still_watched=still_watched)
        self._apply(decisions)

    def beat(self, beat: LauncherBeat, *, connection: Any = None) -> bool:
        """Feed one parsed beat; answers ``watching`` — whether the beat's ``game`` is now watched."""
        if beat.supervise and (beat.pid, beat.executable) != self._verified:
            if not self._relauncher.same_executable(beat.pid, beat.executable):
                logger.warning(RELAUNCH_RECEIPT, "launcher_identity_mismatch", "-", beat.pid, "-", "-")
                return False
            self._verified = (beat.pid, beat.executable)
            self._launcher_environ = (beat.pid, self._relauncher.environment(beat.pid))
            self._signin = self._relauncher.signin()
        created, gone = parent_watch.process_create_time(beat.pid), self.state.quit
        if gone is not None and policy.same_process(gone, (beat.pid, created)):
            self._save_facts()
            return False
        handed = self._watch_game(beat)
        with self._lock:
            self._state, decisions = policy.on_beat(self._state, beat, created=created, game=handed)
            self._beat_connection = connection
        saved = self._save_facts()  # before the answer: the launcher may leave as soon as it hears it
        self._apply(decisions)
        self._ensure_ticker()
        return saved and handed is Handed.WATCHED

    def connection_closed(self, connection: Any) -> None:
        """The connection that last beat closed; any other connection's close is not ours."""
        with self._lock:
            if connection is None or connection is not self._beat_connection:
                return
            self._beat_connection = None
            self._state, decisions = policy.on_connection_dropped(self._state)
        self._apply(decisions)

    def stop(self) -> None:
        self._stopped.set()
        self._games.stop()
        watch = self._watch
        if watch is not None:
            watch.disarm()

    def _pid_gone(self, pid: int) -> None:
        self._hear_left_quit()
        with self._lock:
            self._state, decisions = policy.on_pid_gone(self._state, pid, now=self._clock(),
                                                        games_watched=self._games.watching)
        self._save_facts()
        self._apply(decisions)

    def _tick(self) -> None:
        while not self._stopped.wait(self._tick_seconds):
            self._tick_once()

    def _tick_once(self) -> None:
        if self.state.relaunch_awaiting is not None:
            self._hear_left_quit()
        ending, last = not self._effects.may_relaunch(), self._started
        started = None if last is None else (last.pid, last.poll())
        with self._lock:
            self._state, decisions = policy.on_tick(self._state, self._clock(), ending=ending, started=started)
        self._apply(decisions)

    def _ensure_ticker(self) -> None:
        with self._lock:
            if self._ticker is not None or self._stopped.is_set():
                return
            self._ticker = threading.Thread(target=self._tick, name="harness-launcher-beat-clock", daemon=True)
        self._ticker.start()

    def _arm(self, pid: int) -> None:
        created = self._create_times[pid] = parent_watch.process_create_time(pid)
        old, self._watch = self._watch, parent_watch.start_parent_watch(
            pid, lambda: self._pid_gone(pid), poll_seconds=self._poll_seconds, create_time=created)
        if old is not None:
            old.disarm()

    def _save_facts(self) -> bool:
        """The facts are on disk now; a write that failed is tried again on the next beat."""
        return _facts(self.state) == self._saved or self._persist()

    def _persist(self) -> bool:
        with self._persist_lock:  # read and write in one step: the newest state is the one left on disk
            state = self.state
            beat = state.last_beat
            try:
                write_json_atomic(launcher_supervision_state_path(), {
                    "version": 1,
                    "relaunches": list(state.relaunches),
                    "watched_pid": state.watched_pid,
                    "owed_return": state.owed,
                    "signin": self._signin,
                    "quit": None if state.quit is None else {"pid": state.quit[0], "created": state.quit[1]},
                    "last_beat": None if beat is None else {
                        "pid": beat.pid, "created": state.created, "state": beat.state.value,
                        "executable": beat.executable, "window_visible": beat.window_visible,
                        "supervise": beat.supervise},
                })
            except OSError as exc:
                logger.warning("launcher_supervision event=state_unwritten error=%s", type(exc).__name__)
                return False
            self._saved = _facts(state)
            return True

    def _later(self, delay: float, run: Callable[..., None], *args: Any) -> None:
        timer = threading.Timer(delay, run, args=args)
        timer.name, timer.daemon = "harness-launcher-relaunch", True
        timer.start()

    def _relaunch(self, reason: RelaunchReason, beat: LauncherBeat) -> None:
        """The backoff elapsed: spawn the launcher ``beat`` named, unless this runtime is ending, a launcher has
        beaten since, or the return it was owed is already made."""
        returning = reason is RelaunchReason.GAME_ENDED
        self._hear_left_quit()
        with self._spawn_lock:
            state = self.state
            answered = state.last_beat is not beat or (returning and state.owed is None)
            if answered or self._stopped.is_set() or not self._effects.may_relaunch():
                logger.info(RELAUNCH_RECEIPT, "relaunch_skipped", reason.value, beat.pid, "-", "-")
                return
            if returning and self._relauncher.signin() != self._signin:
                logger.info(RELAUNCH_RECEIPT, "return_dropped_signed_out", reason.value, beat.pid, "-", "-")
                with self._lock:
                    self._state = policy.on_signed_out(self._state)
                self._save_facts()
                return
            self._started = None
            environ = self._relaunch_environ(beat.pid)
            if environ is None:
                logger.warning(RELAUNCH_RECEIPT, "relaunch_no_environment", reason.value, beat.pid, "-", "-")
                return
            argv = relaunch_argv(beat.executable, reason.value, start_hidden=not beat.window_visible)
            self._started = started = self._relauncher.spawn(argv, environ)
            if returning:
                with self._lock:
                    if self._state.last_beat is beat:  # not when it has beaten already
                        self._state = policy.on_returned(self._state, started=started is not None)
                self._save_facts()
                self._ensure_ticker()  # a start that failed is retried by the clock
        logger.info(RELAUNCH_RECEIPT, "relaunched" if started else "relaunch_unspawned", reason.value,
                    beat.pid, started.pid if started else "-", "-")

    def _relaunch_environ(self, pid: int) -> dict[str, str] | None:
        """The environment the launcher ``pid`` ran with, or ``None`` when this serve cannot know it."""
        captured = self._launcher_environ
        if captured is not None and captured[0] == pid and captured[1] is not None:
            return captured[1]
        if pid == self._spawner_pid or self._service:
            return dict(os.environ)
        return None

    def _apply(self, decisions: list[Decision]) -> None:
        if any(decision.relaunch is not None or decision.drain is not None for decision in decisions):
            self._persist()
        for decision in decisions:
            beat = self.state.last_beat
            logger.info(RECEIPT, decision.record.value, beat.pid if beat else self.state.watched_pid,
                        beat.state.value if beat else "-", decision.drain or "-", decision.note_end or "-")
            if decision.kill_pid is not None:
                killed = self._relauncher.kill(decision.kill_pid, self._create_times.get(decision.kill_pid))
                logger.info(RELAUNCH_RECEIPT, "killed" if killed else "kill_refused", "-", decision.kill_pid,
                            "-", "-")
            if decision.relaunch is not None and beat is not None and not self._effects.may_relaunch():
                logger.info(RELAUNCH_RECEIPT, "relaunch_skipped", decision.relaunch.value, beat.pid, "-", "-")
            elif decision.relaunch is not None and beat is not None:
                logger.info(RELAUNCH_RECEIPT, "relaunch_scheduled", decision.relaunch.value,
                            beat.pid, "-", decision.delay)
                self._later(decision.delay, self._relaunch, decision.relaunch, beat)
            if decision.retarget_pid is not None and not self._stopped.is_set():
                self._arm(decision.retarget_pid)
            if decision.note_end is not None:
                self._effects.note_end(decision.note_end)
            if decision.drain is not None:
                self.stop()
                self._effects.drain(decision.drain, beat.pid if beat else None)
