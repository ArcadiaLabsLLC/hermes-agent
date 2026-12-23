"""The run's working directory and the in-flight run census (one lock, one
counter, one writer).
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import os
from pathlib import Path
from threading import Condition, Lock, RLock, get_ident, local

from agent_runtime.chat_turn import ProfileRunnerError
from agent_runtime.vocabulary import HarnessLockUnavailable

__layer__ = "stores"

__all__ = [
    "_ACTIVE_RUNS",
    "_ACTIVE_RUNS_LOCK",
    "_PROCESS_HOME",
    "_agent_workdir",
    "_counted_agent_run",
    "_posix_process_home",
    "_validate_workdir",
    "_workspace_turnstile",
    "root_run_lock",
]


def _validate_workdir(workdir: Path | None) -> None:
    if workdir is None:
        return
    path = Path(workdir).expanduser()
    if not path.is_dir():
        raise ProfileRunnerError("requested agent workdir does not exist or is not a directory")


@contextmanager
def _agent_workdir(workdir: Path | None):
    """Ground this run in *workdir* CONTEXT-LOCALLY: no ``os.chdir``, no env write.

    Run-serialization S4. The directory reaches the tools through upstream's own
    per-context channel, the terminal scope (``terminal_backends.terminal_scope``): every
    ``TERMINAL_*`` read (``terminal_env`` / ``_tenv``) and ``resolve_agent_cwd()`` answer
    from it, so the terminal tool, the file tools' workspace anchor, context-file
    discovery and the system prompt all see this run's directory while another run in
    the same process sees its own. The scope is this run's current policy with
    ``TERMINAL_CWD`` replaced: a bound scope is copied, an unbound one is the process
    env's ``TERMINAL_*`` after upstream's one-shot config bridge — the same values the
    tools read before, so only the directory changes. A refusal scope is kept as is
    (the run cannot use a terminal; grounding does not lift that).
    """

    if workdir is None:
        yield
        return
    path = Path(workdir).expanduser().resolve()
    if not path.is_dir():
        raise ProfileRunnerError("requested agent workdir could not be entered")
    from terminal_backends.terminal_scope import (
        TerminalPolicyRefusal,
        get_terminal_scope,
        reset_terminal_scope,
        set_terminal_scope,
    )

    current = get_terminal_scope()
    if isinstance(current, TerminalPolicyRefusal):
        yield
        return
    if current is None:
        from agent_runtime.upstream_doors import ensure_terminal_env_bridged
        from agent_runtime.install_roots import runs_here

        if runs_here("tools.terminal_tool"):  # a profile with no terminal (the phone) has no env to bridge
            ensure_terminal_env_bridged()
        current = {key: value for key, value in os.environ.items() if key.startswith("TERMINAL_")}
    from agent.runtime_cwd import reset_session_cwd, set_session_cwd

    from hermes_constants import get_hermes_home

    # The run's own profile's policy with its directory swapped in: inside a bound scope upstream (v0.23.6)
    # takes a policy only from the agent that owns it, which is the profile this run is bound to.
    token = set_terminal_scope({**current, "TERMINAL_CWD": str(path)}, profile_home=get_hermes_home())
    # The run's turn thread is the gateway's (one turn engine), which pins its session's cwd for the
    # turn; that pin outranks TERMINAL_CWD in ``resolve_agent_cwd``, so the run pins its own over it.
    cwd_token = set_session_cwd(str(path))
    try:
        yield
    finally:
        reset_session_cwd(cwd_token)
        reset_terminal_scope(token)


#: How long a starting run waits for a workspace writer: a restore takes seconds.
WRITER_WAIT_SECONDS = 10.0


@contextmanager
def _workspace_turnstile():
    """Pass once through the workspace writer's lock (``store.workspace_writer_lock``): a run never STARTS while files
    or ids are rewritten under it, whichever process writes. It waits :data:`WRITER_WAIT_SECONDS`, then is refused.
    The writers (a checkpoint restore, an undo, a realm re-key) hold it for the write and refuse while a run is in
    flight."""

    from agent_runtime.store import workspace_writer_lock

    try:
        with workspace_writer_lock(wait_seconds=WRITER_WAIT_SECONDS):
            pass
    except HarnessLockUnavailable as exc:
        raise ProfileRunnerError("Eternia is changing files right now. Send the message again in a moment.") from exc
    yield


#: Key a run with no chat root shares: unrooted runs keep serializing among themselves.
UNROOTED_RUN_KEY = "<unrooted>"

_ROOT_LOCKS_GUARD = Lock()
#: ``root key -> [RLock, holders]``; an entry lives while anyone holds or waits on it.
_ROOT_LOCKS: dict[str, list] = {}
@contextmanager
def root_run_lock(root_key: str | None):
    """One run at a time per chat root (run-serialization S5). Other roots run alongside.

    The conversation model needs this regardless of process state: two turns of one
    root would interleave one transcript. Reentrant, so a nested run of the same root
    on the same thread (a relay hop back into its own root) does not deadlock itself.
    """

    key = str(root_key or "").strip() or UNROOTED_RUN_KEY
    with _ROOT_LOCKS_GUARD:
        entry = _ROOT_LOCKS.setdefault(key, [RLock(), 0])
        entry[1] += 1
    lock = entry[0]
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _ROOT_LOCKS_GUARD:
            entry[1] -= 1
            if entry[1] == 0 and _ROOT_LOCKS.get(key) is entry:
                del _ROOT_LOCKS[key]


class _ProcessHomeGate:
    """``HOME`` is ONE process value: runs that want the same one hold it together, any other waits.

    ``os.path.expanduser`` / ``Path.home()`` read ``HOME`` on POSIX and have no context hook, so a
    run whose profile carries a ``home/`` directory still needs the process write. What that needs
    is that every run in flight wants the value in force — not that one run is in flight. Until
    2026-11-12 this was one ``RLock`` held for each run's whole body, bound or not: an agent
    waiting on a slow model call froze every other agent's next turn before its agent was even
    built (RT-NEW-TURN-WAITS-ON-ANOTHER-AGENTS-MODEL-CALL: 80-143 s, live), although on a host no
    profile has a ``home/`` and nothing was ever written.

    * ``value`` is the ``HOME`` in force: a path, or ``None`` for "the process's own, unwritten".
      Runs wanting it enter side by side; the first in writes it, the last out restores it.
    * A run wanting another value waits until the holders are out, and holds its place in line:
      later arrivals queue behind it, so same-value traffic cannot starve it.
    * Reentrant per thread, as the ``RLock`` was. A nested run that writes nothing, or wants the
      value in force, joins. A nested run wanting ANOTHER value takes ``HOME`` to itself: it waits
      for every other holder to leave, nobody enters while it runs, and its exit puts the outer
      value back. Two threads asking for that at once would wait on each other for ever; the
      second is refused instead (no production path nests a run in-process: an inline send from
      inside a run goes to a child process, ``agent_runtime/agent_requests/agent_chat/send.py``).

    The upstream door that retires the write itself is run-serialization decision 3 (row
    ``RT-POSIX-TURNS-SERIALIZE-BEHIND``): runs whose profiles carry DIFFERENT ``home/``
    directories still take turns.
    """

    def __init__(self) -> None:
        self._changed = Condition()
        self._value: str | None = None
        self._holders = 0
        self._line: deque[object] = deque()
        #: What ``HOME`` and ``HERMES_REAL_HOME`` were before the first holder of the value in force wrote them.
        self._before: dict[str, str | None] = {}
        #: The thread a nested run gave ``HOME`` to alone; nobody else enters while it is set.
        self._sole_owner: int | None = None
        self._held = local()

    @staticmethod
    def _write(home: str | None) -> dict[str, str | None]:
        """Point ``HOME`` at ``home`` (``None`` writes nothing); what the names held before, to put back.

        ``HERMES_REAL_HOME`` names the person's home for as long: upstream's ``get_real_home`` asks it first, and
        code outside the run has no other way to it while ``HOME`` is a profile's."""

        from hermes_constants import get_real_home

        before = {name: os.environ.get(name) for name in ("HOME", "HERMES_REAL_HOME")}
        if home is not None:
            # MUTATION: leave this out and test_the_real_home_stays_known reads the profile's home for the person's.
            os.environ["HERMES_REAL_HOME"] = before["HERMES_REAL_HOME"] or get_real_home()
            os.environ["HOME"] = home
        return before

    @staticmethod
    def _restore(home: str | None, before: dict[str, str | None]) -> None:
        if home is None:
            return
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    @contextmanager
    def hold(self, home: str | None):
        depth = getattr(self._held, "depth", 0)
        me = get_ident()
        sole = False
        with self._changed:
            if depth and (home is None or home == self._value):
                pass  # joins the value in force; nothing to write or put back
            elif depth:
                if self._sole_owner not in (None, me):
                    raise ProfileRunnerError("another run is changing the process home; a nested run cannot")
                sole, outer_owner = True, self._sole_owner
                self._sole_owner = me
                try:
                    while self._holders > depth:
                        self._changed.wait()
                except BaseException:
                    self._sole_owner = outer_owner
                    self._changed.notify_all()
                    raise
                outer_value, self._value = self._value, home
                before = self._write(home)
            else:
                place = object()
                self._line.append(place)
                try:
                    while not (self._line[0] is place and self._sole_owner is None
                               and (self._holders == 0 or self._value == home)):
                        self._changed.wait()
                finally:
                    self._line.remove(place)
                    self._changed.notify_all()
                if self._holders == 0:
                    self._value = home
                    self._before = self._write(home)
            self._holders += 1
        self._held.depth = depth + 1
        try:
            yield
        finally:
            self._held.depth = depth
            with self._changed:
                self._holders -= 1
                if sole:
                    self._restore(home, before)
                    self._value, self._sole_owner = outer_value, outer_owner
                elif self._holders == 0:
                    self._restore(self._value, self._before)
                    self._value = None
                self._changed.notify_all()


#: The one gate every POSIX run passes for the ONE process write left: ``HOME`` (and the real home's name beside it).
_PROCESS_HOME = _ProcessHomeGate()


@contextmanager
def _posix_process_home(binding):
    """POSIX: point ``HOME`` at the profile's ``home/`` for the run, beside every run that wants the same.

    A profile without a ``home/``, or with an empty one, writes nothing and runs beside every other such run; see
    :class:`_ProcessHomeGate` for what waits and why that is all the write needs.
    Native Windows: a no-op — ``ntpath.expanduser`` reads ``USERPROFILE``, never ``HOME``
    (measured, field notes S1), and every factory-built child computes its own ``HOME``.
    """

    if os.name == "nt":
        yield
        return
    profile_home = getattr(binding, "profile_home", None)
    home_dir = Path(profile_home) / "home" if profile_home is not None else None
    with _PROCESS_HOME.hold(str(home_dir) if _holds_anything(home_dir) else None):
        yield


def _holds_anything(home_dir: Path | None) -> bool:
    """The profile's ``home/`` exists AND holds an entry: only then is there anything for ``~`` to find.

    Upstream's ``create_profile`` makes every new profile an empty ``home/`` (``_PROFILE_DIRS``), and every
    agent is made through it since ee38f8cf1b. Pointing ``HOME`` at an empty directory finds nothing an
    in-process ``~`` reader could use (the ``~/.codex`` / ``~/.qwen`` files are not there), yet made each
    new agent want its own ``HOME``, so it waited for every other agent's run to leave the gate: one
    agent's held model call froze another's turn again (RT-NEW-TURN-WAITS-ON-ANOTHER-AGENTS-MODEL-CALL,
    red from 13a0bd0784). Children still get the profile's ``home/`` as theirs (``hermes_constants``'
    ``_profile_home_path`` checks only that it exists); once one writes into it, the next run writes it.
    """

    if home_dir is None:
        return False
    try:
        with os.scandir(home_dir) as entries:
            return next(entries, None) is not None
    except OSError:
        return False


#: Agent turns this process is inside right now. Not a lock and never waited on.
_ACTIVE_RUNS_LOCK = Lock()


_ACTIVE_RUNS = 0


@contextmanager
def _counted_agent_run():
    global _ACTIVE_RUNS
    with _ACTIVE_RUNS_LOCK:
        _ACTIVE_RUNS += 1
    try:
        yield
    finally:
        with _ACTIVE_RUNS_LOCK:
            _ACTIVE_RUNS -= 1


def _reset_active_runs() -> None:
    """Back to a fresh import's count: no run in flight (the process-state reset between tests)."""

    global _ACTIVE_RUNS
    with _ACTIVE_RUNS_LOCK:
        _ACTIVE_RUNS = 0


from agent_runtime.vocabulary import register_process_state

#: Process scope on purpose: the count answers "is this PROCESS inside an agent run", the
#: question the demote deferral asks.
register_process_state(__name__, _reset_active_runs, holds=("_ACTIVE_RUNS",))
