"""The supervision transition table: state × event → the decisions to carry out. No I/O.

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher. Slice W1:
the harness answers beats, re-targets its parent watch to each beat's pid, tells a Quit from a crash
from a hang, and records each. Slice W2 (decisions 4–9): a SUPERVISED (``supervise: true``) launcher
that crashes, or hangs 45 awake seconds while ``running``, is relaunched from its last beat — a hang
first kills that one pid — after a 2 s / 10 s / 30 s backoff, at most :data:`RESTART_LIMIT` times per
rolling :data:`RESTART_WINDOW_SECONDS`; the next one drains ``launcher_restart_limit`` instead. A
relaunch no beat answers within :data:`RELAUNCH_BEAT_SECONDS` awake seconds counts as failed and
spends the budget again, unless the started launcher still runs or ended with code 0 (:func:`_came_up`).
``quitting``, ``closing_for_game``, ``supervise: false`` and a ``suspended``
launcher handed a ``game`` keep W1's rows: a runtime started with ``--parent-pid`` (``bound``) drains,
any other records. A runtime no launcher ever beat to behaves as it did before this module existed.

Two facts are kept apart from the watch on a game and from its play session, and outlive a harness restart:

* **The owed return** (``SupervisionState.owed``) — a supervised beat, ``suspended`` over a watched game or
  closing for one watched or just over, says "if this process goes, bring it back once no watched game
  runs". It comes due in either order (:func:`on_pid_gone`, :func:`on_game_ended`), shown and unbudgeted, as
  ``game_ended``. A crash while suspended over a watched game returns the same way: a lost
  ``closing_for_game`` looks exactly like it. An awake beat, another process's beat or a sign-out withdraws
  it; a beat whose game is refused changes nothing. ``suspended`` over a game already over owes no more than a
  ``crashed`` return, or a launcher that crashes as it suspends would be started for ever.
* **Quit** (``SupervisionState.quit``) — names the process. It withdraws the return, and every later beat of
  that process is ignored; never by ``seq``, which restarts inside one process. One that reached no link is a
  file (:func:`on_quit_note`).

Every function returns ``(new_state, decisions)``; the wiring (:mod:`.watchdog`) carries each
decision out and logs one receipt line per decision.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from agent_runtime.launcher_supervision.contract import Handed, LauncherBeat, LauncherState, QuitNote

__layer__ = "policy"

__all__ = [
    "BACKOFF_SECONDS",
    "BOOT_BEAT_SECONDS",
    "END_LAUNCHER_QUIT",
    "END_LAUNCHER_RESTART_LIMIT",
    "END_PARENT_EXITED",
    "HANG_SECONDS",
    "QUIT_GRACE_SECONDS",
    "RELAUNCH_BEAT_SECONDS",
    "RESTART_LIMIT",
    "RESTART_WINDOW_SECONDS",
    "SLEEP_GAP_TICKS",
    "TICK_SECONDS",
    "Decision",
    "Record",
    "RelaunchReason",
    "SupervisionState",
    "on_beat",
    "on_boot_wait_over",
    "on_connection_dropped",
    "on_game_ended",
    "on_pid_gone",
    "on_quit_note",
    "on_returned",
    "on_signed_out",
    "on_tick",
    "same_process",
]

#: The beat clock's tick, and the launcher's beat cadence (§2: every 5 s) is five of them.
TICK_SECONDS = 1.0
#: §2: hung = no beat for 45 s of time the harness was awake.
HANG_SECONDS = 45.0
#: Decision 5: a tick whose wall-clock gap exceeds this many tick lengths means the machine slept.
SLEEP_GAP_TICKS = 3
#: Decision 4: a ``quitting`` launcher still alive this long later is not waited on further.
QUIT_GRACE_SECONDS = 30.0

#: The end-reason words this table drains with (``agent_runtime.serve_process.end_reason.EndReason``
#: spells the same words; a test pins them equal, since this layer may not import the serve).
END_PARENT_EXITED = "parent_exited"
END_LAUNCHER_QUIT = "launcher_quit"
END_LAUNCHER_RESTART_LIMIT = "launcher_restart_limit"

#: Decision 7: crash/hang relaunches per rolling window, then the fail-safe drain.
RESTART_LIMIT = 3
RESTART_WINDOW_SECONDS = 600.0
#: Decision 7: the wait before the 1st, 2nd and 3rd relaunch of a window.
BACKOFF_SECONDS: tuple[float, ...] = (2.0, 10.0, 30.0)
#: Decision 7: a relaunched launcher that has not beat this many awake seconds after its spawn failed.
RELAUNCH_BEAT_SECONDS = 60.0
#: A booting harness that finds a return already due waits this long for a beat: a launcher may have started it.
BOOT_BEAT_SECONDS = 15.0
_CREATE_TIME_TOLERANCE = 0.5


class RelaunchReason(StrEnum):
    """The ``--harness-relaunch=<reason>`` word (§2). ``game_ended`` spends the budget only to retry."""

    CRASHED = "crashed"
    HUNG = "hung"
    GAME_ENDED = "game_ended"


class Record(StrEnum):
    """What one decision records: the ``launcher_supervision`` receipt's ``event`` word."""

    RETARGETED = "retargeted"
    QUITTING = "quitting"
    QUIT = "quit"
    CRASHED = "crashed"
    EXITED_UNSUPERVISED = "exited_unsupervised"
    CLOSED_FOR_GAME = "closed_for_game"
    UNBEATEN_PARENT_EXITED = "unbeaten_parent_exited"
    HUNG = "hung"
    CONNECTION_DROPPED = "connection_dropped"
    RELAUNCH_FAILED = "relaunch_failed"
    RELAUNCH_UNLINKED = "relaunch_unlinked"
    RESTART_LIMIT = "restart_limit"
    GAME_ENDED = "game_ended"


@dataclass(frozen=True, slots=True)
class Decision:
    record: Record
    #: Drain this runtime, ending with this word. ``None``: keep serving.
    drain: str | None = None
    #: Latch this end-reason word now (first wins), without draining.
    note_end: str | None = None
    #: Disarm the parent watch and arm one on this pid.
    retarget_pid: int | None = None
    #: Terminate this one pid (never its tree) before anything else (decision 5).
    kill_pid: int | None = None
    #: Spawn the last beat's ``executable`` with ``--harness-relaunch=<this>`` after ``delay`` seconds.
    relaunch: RelaunchReason | None = None
    delay: float = 0.0


@dataclass(frozen=True, slots=True)
class SupervisionState:
    #: Started with ``--parent-pid``: the launcher's exit ends this runtime (the bundled lifetime).
    bound: bool
    watched_pid: int | None
    last_beat: LauncherBeat | None = None
    #: Awake seconds since the last beat (decision 5's clock).
    awake_since_beat: float = 0.0
    last_tick_wall: float | None = None
    hang_recorded: bool = False
    #: Awake seconds since the ``quitting`` beat.
    quitting_awake: float = 0.0
    quit_grace_spent: bool = False
    #: Wall-clock times of the budgeted relaunches still inside the window (persisted by the watchdog).
    relaunches: tuple[float, ...] = ()
    #: Awake seconds since a relaunch's spawn that no beat has answered yet (``None``: none owed).
    relaunch_awaiting: float | None = None
    #: When the last beat's process started (``None``: unreadable); with its pid, which process that is.
    created: float | None = None
    #: How the last beat's process comes back once it is gone and no watched game runs (``None``: it does not).
    owed: RelaunchReason | None = None
    #: The process that quit, ``(pid, created)``; its later beats are ignored.
    quit: tuple[int, float | None] | None = None


#: Pid gone → what it was, keyed by the last beat's state (``None``: no beat ever arrived).
_PID_GONE_RECORD: dict[LauncherState | None, Record] = {
    None: Record.UNBEATEN_PARENT_EXITED,
    LauncherState.RUNNING: Record.CRASHED,
    LauncherState.SUSPENDED: Record.CRASHED,
    LauncherState.CLOSING_FOR_GAME: Record.CLOSED_FOR_GAME,
    LauncherState.QUITTING: Record.QUIT,
}
#: A crash under ``supervise: false`` (a debug build) is recorded as an unsupervised exit.
_UNSUPERVISED: dict[Record, Record] = {Record.CRASHED: Record.EXITED_UNSUPERVISED}
#: The word a bound runtime drains with, per record; every other pid-gone record drains ``parent_exited``.
_DRAIN_WORD: dict[Record, str] = {Record.QUIT: END_LAUNCHER_QUIT}
#: The launcher states whose pid exiting is a relaunched crash, given ``supervise`` (decisions 4 and 6).
_RELAUNCHED_ON_CRASH = frozenset({LauncherState.RUNNING, LauncherState.SUSPENDED})


def _relaunched(beat: LauncherBeat | None) -> bool:
    """Does this last beat's pid exiting relaunch? Supervised, running or suspended with no game."""
    return (beat is not None and beat.supervise and beat.state in _RELAUNCHED_ON_CRASH
            and not (beat.state is LauncherState.SUSPENDED and beat.game is not None))


def _budgeted(state: SupervisionState, record: Record, reason: RelaunchReason, now: float,
              kill_pid: int | None = None) -> tuple[SupervisionState, list[Decision]]:
    """Spend one relaunch of the rolling budget, or drain ``launcher_restart_limit`` when it is spent."""
    recent = tuple(at for at in state.relaunches if now - at < RESTART_WINDOW_SECONDS)
    if len(recent) >= RESTART_LIMIT:
        return (replace(state, relaunches=recent, relaunch_awaiting=None, owed=None),
                [Decision(record, kill_pid=kill_pid),
                 Decision(Record.RESTART_LIMIT, drain=END_LAUNCHER_RESTART_LIMIT)])
    delay = BACKOFF_SECONDS[len(recent)]
    return (replace(state, relaunches=(*recent, now), relaunch_awaiting=-delay),
            [Decision(record, kill_pid=kill_pid, relaunch=reason, delay=delay)])


def same_process(one: tuple[int, float | None], other: tuple[int, float | None]) -> bool:
    """The same pid, and no start time that says it was reused."""
    return one[0] == other[0] and (one[1] is None or other[1] is None
                                   or abs(one[1] - other[1]) <= _CREATE_TIME_TOLERANCE)


def _owed(state: SupervisionState, beat: LauncherBeat, process: tuple[int, float | None],
          game: Handed) -> RelaunchReason | None:
    """What this beat's process is owed should it go without quitting. A refused game changes nothing, and a
    launcher suspended over a game that is over keeps what it was owed, else its crash is an ordinary one."""
    if not beat.supervise or beat.state not in (LauncherState.SUSPENDED, LauncherState.CLOSING_FOR_GAME):
        return None
    if game is Handed.WATCHED or (game is Handed.ENDED and beat.state is LauncherState.CLOSING_FOR_GAME):
        return RelaunchReason.GAME_ENDED
    same = state.last_beat is not None and same_process((state.last_beat.pid, state.created), process)
    owed = state.owed if same else None
    return owed or (RelaunchReason.CRASHED if game is Handed.ENDED else None)


def _bring_back(state: SupervisionState, record: Record, now: float) -> tuple[SupervisionState, list[Decision]]:
    """The owed return is due. ``game_ended`` stays owed until the launcher is started (:func:`on_returned`),
    so a harness that is ending leaves it to the next one."""
    if state.owed is RelaunchReason.CRASHED:
        return _budgeted(replace(state, owed=None), record, RelaunchReason.CRASHED, now)
    return state, [Decision(record, relaunch=state.owed)]


def on_game_ended(state: SupervisionState, *, now: float = 0.0,
                  still_watched: bool = False) -> tuple[SupervisionState, list[Decision]]:
    """A watched game ended at wall-clock ``now``. It brings back the launcher that is owed a return and gone,
    once no other game is watched; else it only records."""
    if state.owed is None or state.watched_pid is not None or still_watched:
        return state, [Decision(Record.GAME_ENDED)]
    return _bring_back(state, Record.GAME_ENDED, now)


def on_boot_wait_over(state: SupervisionState, *, now: float,
                      games_watched: bool) -> tuple[SupervisionState, list[Decision]]:
    """:data:`BOOT_BEAT_SECONDS` after a boot that found a return owed: bring it back if it is due."""
    if state.owed is None or state.watched_pid is not None or games_watched:
        return state, []
    return _bring_back(state, Record.GAME_ENDED, now)


def on_returned(state: SupervisionState, *, started: bool) -> SupervisionState:
    """The ``game_ended`` return was tried. Started, nothing is owed or awaited: a person may quit it before its
    link is up. Not started, it stays owed and is retried through the budget after :data:`RELAUNCH_BEAT_SECONDS`."""
    return replace(state, relaunch_awaiting=None, owed=None) if started else replace(state, relaunch_awaiting=0.0)


def on_signed_out(state: SupervisionState) -> SupervisionState:
    """The sign-in the return was made in is over: nothing is owed."""
    return replace(state, owed=None, relaunch_awaiting=None)


def on_beat(state: SupervisionState, beat: LauncherBeat, *, created: float | None = None,
            game: Handed = Handed.REFUSED) -> tuple[SupervisionState, list[Decision]]:
    """A beat of the process started at ``created``: re-target to its pid, latch ``launcher_quit`` on
    ``quitting``, reset the clocks. ``game``: what became of the beat's game."""

    process = (beat.pid, created)
    if state.quit is not None and same_process(state.quit, process):
        return state, []
    decisions: list[Decision] = []
    if beat.pid != state.watched_pid:
        decisions.append(Decision(Record.RETARGETED, retarget_pid=beat.pid))
    quitting = beat.state is LauncherState.QUITTING
    if quitting:
        decisions.append(Decision(Record.QUITTING, note_end=END_LAUNCHER_QUIT if state.bound else None))
    return replace(state, watched_pid=beat.pid, last_beat=beat, created=created, awake_since_beat=0.0,
                   hang_recorded=False, quitting_awake=0.0, relaunch_awaiting=None,
                   quit=process if quitting else state.quit,
                   owed=_owed(state, beat, process, game)), decisions


def on_quit_note(state: SupervisionState, note: QuitNote) -> tuple[SupervisionState, bool]:
    """Eternia left word of a Quit in a file; does it count? It does for the last beat's process, and for one that
    never beat while Hermes waits to start one or for one it started: then Eternia's program is all that names it, so
    of two Eternias run from one program the other's Quit counts too."""
    beat = state.last_beat
    since = max(state.created or 0.0, *state.relaunches[-1:], 0.0)
    # MUTATION: leave out the program, the time or the process and test_a_note_that_is_not_about_this_quit reddens.
    if (beat is None or note.executable != beat.executable or note.at < since
            or (note.pid != beat.pid and state.watched_pid is not None)):
        return state, False
    return replace(state, last_beat=replace(beat, state=LauncherState.QUITTING, game=None), quitting_awake=0.0,
                   relaunch_awaiting=None, owed=None,
                   quit=(beat.pid, state.created) if note.pid == beat.pid else state.quit), True


def on_pid_gone(state: SupervisionState, pid: int, *, now: float = 0.0,
                games_watched: bool = False) -> tuple[SupervisionState, list[Decision]]:
    """The watched pid exited at wall-clock ``now``. A stale watch's pid (already re-targeted away
    from, or killed for a hang) decides nothing."""

    if pid != state.watched_pid:
        return state, []
    beat = state.last_beat
    state = replace(state, watched_pid=None)
    if state.owed is not None:
        record = _PID_GONE_RECORD[beat.state]
        return (state, [Decision(record)]) if games_watched else _bring_back(state, record, now)
    if games_watched and beat is not None and beat.supervise and beat.game is not None:
        # Its own game was refused, so this is a crash; another game runs, so it waits for that one.
        return replace(state, owed=RelaunchReason.CRASHED), [Decision(Record.CRASHED)]
    if _relaunched(beat):
        return _budgeted(state, Record.CRASHED, RelaunchReason.CRASHED, now)
    record = _PID_GONE_RECORD[None if beat is None else beat.state]
    if beat is not None and not beat.supervise:
        record = _UNSUPERVISED.get(record, record)
    drain = _DRAIN_WORD.get(record, END_PARENT_EXITED) if state.bound else None
    return state, [Decision(record, drain=drain)]


def on_connection_dropped(state: SupervisionState) -> tuple[SupervisionState, list[Decision]]:
    """The beating connection closed with the pid still alive: not a crash (§2 clarification 2).

    The hang clock already runs from the last beat, so a reconnect that beats inside 45 s
    clears it and one that never comes is a hang — the drop itself decides nothing.
    """

    if state.last_beat is None:
        return state, []
    return state, [Decision(Record.CONNECTION_DROPPED)]


def _came_up(state: SupervisionState, pid: int, code: int | None) -> tuple[SupervisionState, list[Decision]]:
    """The started launcher ``pid`` is there and only has no link (one that uses no agent opens none), or it ended with
    code 0: it handed over to one that was open already, or was closed. No failure, so nothing is started over it. One
    that runs is from now on what a ``--parent-pid`` is before its first beat: a bound runtime ends with it."""
    runs = pid if code is None else None
    return (replace(state, last_beat=None, watched_pid=runs, relaunch_awaiting=None, owed=None),
            [Decision(Record.RELAUNCH_UNLINKED, retarget_pid=runs)])


def on_tick(state: SupervisionState, wall: float, *, ending: bool = False,
            started: tuple[int, int | None] | None = None) -> tuple[SupervisionState, list[Decision]]:
    """One beat-clock tick at wall-clock ``wall``: advance the awake clock, then judge hang and quit grace. A runtime
    that is ``ending`` judges no silence: its launcher has let go of it and beats to the next one. ``started``: the pid
    of the last relaunch and the code it ended with (``None``: it runs)."""

    if state.last_tick_wall is None:
        return replace(state, last_tick_wall=wall), []
    gap = wall - state.last_tick_wall
    awake = 0.0 if gap < 0 or gap > SLEEP_GAP_TICKS * TICK_SECONDS else gap
    awaiting = None if state.relaunch_awaiting is None else state.relaunch_awaiting + awake
    state = replace(state, last_tick_wall=wall, awake_since_beat=state.awake_since_beat + awake,
                    quitting_awake=state.quitting_awake + awake, relaunch_awaiting=awaiting)
    beat = state.last_beat
    if beat is None:
        return state, []
    if not ending and awaiting is not None and awaiting >= RELAUNCH_BEAT_SECONDS:
        # MUTATION: leave this out and test_a_relaunched_eternia_that_only_has_no_link reddens.
        if started is not None and not started[1]:
            return _came_up(state, *started)
        return _budgeted(state, Record.RELAUNCH_FAILED, state.owed or RelaunchReason.CRASHED, wall)
    if (not ending and beat.state is LauncherState.RUNNING and not state.hang_recorded and state.watched_pid is not None
            and state.awake_since_beat >= HANG_SECONDS):
        if beat.supervise:
            # Kill the hung pid and stop watching it, so its exit is not ALSO read as a crash.
            hung = replace(state, hang_recorded=True, watched_pid=None)
            return _budgeted(hung, Record.HUNG, RelaunchReason.HUNG, wall, kill_pid=state.watched_pid)
        return replace(state, hang_recorded=True), [Decision(Record.HUNG)]
    if (beat.state is LauncherState.QUITTING and state.bound and not state.quit_grace_spent
            and state.quitting_awake >= QUIT_GRACE_SECONDS):
        return replace(state, quit_grace_spent=True), [Decision(Record.QUIT, drain=END_LAUNCHER_QUIT)]
    return state, []
