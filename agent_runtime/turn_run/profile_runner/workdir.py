"""The run's working directory, and the locks a run starts behind."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
from threading import Lock, RLock

from agent_runtime.chat_turn import ProfileRunnerError
from agent_runtime.vocabulary import HarnessLockUnavailable

__layer__ = "stores"

__all__ = [
    "_agent_workdir",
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
