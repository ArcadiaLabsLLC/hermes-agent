"""The relaunch's I/O: verify the beat's executable, kill one hung pid, spawn the launcher detached.

Manual: ``docs/agent-runtime-harness/09-multi-device-runtime.md`` § The runtime outlives the launcher
(slice W2). :mod:`.policy` decides WHEN; this module is the only code that touches another process.

* **Identity** — a beat's ``executable`` must real-path to the same file as ``psutil.Process(pid).exe()``.
  That is what stops a local caller turning a beat into "run this program": the harness only ever
  relaunches the binary the launcher it watched was actually running. Unreadable is a mismatch.
* **Kill** — the one pid (``psutil.Process.kill``: ``TerminateProcess`` / ``SIGKILL``), never its tree,
  so a game the launcher started survives; refused when the pid's creation time is not the one the
  watch recorded (a reused pid is not the launcher).
* **Spawn** — ``[executable, --harness-relaunch=<reason>, (--start-hidden)]`` (never hidden for
  ``game_ended``: the launcher reopens shown after a game), out of the harness's process tree (``windows_detach_flags`` on Windows, ``start_new_session`` on POSIX), with the
  environment of the LAUNCHER it replaces minus every ``HERMES_*`` variable — read from that launcher's
  pid when its identity is verified (:func:`launcher_environ`), because one serve can be shared by several
  launchers and its own environment is only its spawner's (row ``RT-RELAUNCH-ENV-FROM-SPAWNER``; the
  watchdog decides which environment applies).
* **Sign-in** (:func:`signin`) — names the sign-in this process runs in, so a return owed before a sign-out,
  a shutdown or a power cut is not made in the next one.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence

from agent_runtime.launcher_supervision.policy import RelaunchReason

__layer__ = "lanes"

__all__ = [
    "RELAUNCH_FLAG",
    "START_HIDDEN_FLAG",
    "Relauncher",
    "kill_one",
    "launcher_environ",
    "relaunch_argv",
    "relaunch_env",
    "same_executable",
    "signin",
    "spawn_detached",
]

#: The launcher's flags (§2, the launcher plan's wire): the reason word, and the hidden start.
RELAUNCH_FLAG = "--harness-relaunch"
START_HIDDEN_FLAG = "--start-hidden"
#: Creation times read twice from ``psutil`` agree to well inside this.
_CREATE_TIME_TOLERANCE = 0.5


def same_executable(pid: int, executable: str) -> bool:
    """Is ``executable`` the file ``pid`` is running? Unreadable (gone, denied) is ``False``."""
    try:
        import psutil

        running = psutil.Process(pid).exe()
    except Exception:
        return False
    if not running:
        return False
    try:
        return os.path.samefile(os.path.realpath(running), os.path.realpath(executable))
    except OSError:
        return False


def kill_one(pid: int, create_time: float | None) -> bool:
    """Terminate ``pid`` alone; ``False`` when it is gone or is no longer the process the watch saw."""
    try:
        import psutil

        process = psutil.Process(pid)
        if create_time is not None and abs(process.create_time() - create_time) > _CREATE_TIME_TOLERANCE:
            return False
        process.kill()
        return True
    except Exception:
        return False


#: The reason whose relaunch is always SHOWN: the launcher parked itself for a game (its last beat,
#: ``closing_for_game``, says ``window_visible: false``) and the owner ruled it reopens shown when the
#: game ends — the launcher ignores the flag on this reason, so it is never sent (row
#: ``RT-RELAUNCH-GAME-ENDED-SHOWN``; launcher ``lib/core/lifecycle/harness_relaunch.dart``).
_ALWAYS_SHOWN_REASON = RelaunchReason.GAME_ENDED


def relaunch_argv(executable: str, reason: str, *, start_hidden: bool) -> list[str]:
    """The relaunch argv; ``--start-hidden`` only when the last beat was hidden AND the reason is not
    ``game_ended`` (:data:`_ALWAYS_SHOWN_REASON`), so the argv says what the launcher will do."""
    argv = [executable, f"{RELAUNCH_FLAG}={reason}"]
    if start_hidden and reason != _ALWAYS_SHOWN_REASON:
        argv.append(START_HIDDEN_FLAG)
    return argv


def relaunch_env(environ: Mapping[str, str]) -> dict[str, str]:
    """``environ`` minus ``HERMES_*``: the launcher picks its own runtime, not this one's."""
    return {key: value for key, value in environ.items() if not key.upper().startswith("HERMES_")}


def launcher_environ(pid: int) -> dict[str, str] | None:
    """The environment ``pid`` runs with; ``None`` when it cannot be read (gone, denied, unsupported)."""
    try:
        import psutil

        environ = psutil.Process(pid).environ()
    except Exception:
        return None
    return dict(environ) if environ else None


def signin() -> str | None:
    """The sign-in this process runs in, the same for every process of it; ``None`` when it cannot be read.

    Windows: the logon session's id, new at every sign-in, fast startup included; both ids where an
    administrator's sign-in is split in two, so an elevated process says the same as an ordinary one. Linux: the boot id and the
    user's graphical session. macOS: when the console was signed in to. A start time of the machine would not
    do: fast startup keeps Windows' uptime running, and a sign-out never touches it."""
    try:
        if sys.platform == "win32":
            import win32api
            import win32security

            read = win32security.GetTokenInformation
            tokens = [win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)]
            if read(tokens[0], win32security.TokenElevationType) != win32security.TokenElevationTypeDefault:
                tokens.append(read(tokens[0], win32security.TokenLinkedToken))
            ids = sorted(read(token, win32security.TokenStatistics)["AuthenticationId"] for token in tokens)
            return ":".join(map(str, ids))
        if sys.platform == "darwin":
            import getpass

            import psutil

            return next(str(user.started) for user in psutil.users()
                        if user.terminal == "console" and user.name == getpass.getuser())
        with open("/proc/sys/kernel/random/boot_id", encoding="utf-8") as boot:
            shown = subprocess.run(["loginctl", "show-user", str(os.getuid()), "--property=Display", "--value"],
                                   capture_output=True, text=True, timeout=5, check=True)
            return f"{boot.read().strip()}:{shown.stdout.strip()}"
    except Exception:
        return None


def spawn_detached(argv: Sequence[str], environ: Mapping[str, str]) -> subprocess.Popen | None:
    """Start ``argv`` outside this process tree with ``environ`` minus ``HERMES_*``; its handle, or ``None``. It is
    waited for in the background, so one that ended is no zombie and its ``poll`` says how.

    Upstream's ``popen_detached`` is the one detach rule: a new session on POSIX; on Windows out of this
    tree's job when it allows breakaway, else inside it."""
    from hermes_cli._subprocess_compat import popen_detached, reap_in_background

    try:
        started = popen_detached(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=relaunch_env(environ), close_fds=True)
    except OSError:
        return None
    reap_in_background(started)
    return started


class Relauncher:
    """The effects as one injectable object (tests substitute it)."""

    def same_executable(self, pid: int, executable: str) -> bool:
        return same_executable(pid, executable)

    def environment(self, pid: int) -> dict[str, str] | None:
        return launcher_environ(pid)

    def signin(self) -> str | None:
        return signin()

    def kill(self, pid: int, create_time: float | None) -> bool:
        return kill_one(pid, create_time)

    def spawn(self, argv: Sequence[str], environ: Mapping[str, str]) -> subprocess.Popen | None:
        return spawn_detached(argv, environ)
