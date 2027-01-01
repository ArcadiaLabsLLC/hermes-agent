"""The other Hermes programs that run the chats of a data root, and how each leaves.

Eternia's own chats run in the serve itself. What else may hold a root is the chats' own process of an older Eternia, a
gateway that a terminal's ``hermes`` started, and one that a person or a service runs. The first leaves for this program
once it is idle; the others only on the person's word (:func:`stop_other_hermes`). Before an install's files are
replaced, :func:`stop_session_owner` ends what a client started.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from agent_runtime.serve.registry.serve_liveness import pid_alive

__layer__ = "lanes"
__all__ = ["OtherHermes", "OwnerRefused", "OwnerStop", "hermes_inside_eternia", "no_new_owner", "other_hermes",
           "stop_other_hermes", "stop_session_owner"]

logger = logging.getLogger(__name__)

_LEAVES_WITHIN_S = 15.0
#: How long a forced stop lets a running reply finish before it ends it, and what the end itself may take.
REPLY_ENDS_WITHIN_S = 20.0
_ENDS_WITHIN_S = 20.0
#: How long ``hermes gateway stop`` may take with a service.
_SERVICE_ENDS_WITHIN_S = 90.0
#: How a gateway says it was started when no service did.
_BY_A_PERSON = frozenset({"manual", "none", "desktop"})


class OtherHermes(NamedTuple):
    """Who else runs a root's chats: ``service``, or ``terminal`` for one started there; ``started_at`` says with the pid
    which process that is."""

    kind: str
    pid: int
    started_at: float | None
    chats: int


class OwnerRefused(RuntimeError):
    """Another owner keeps this root; ``reason`` is a word, the message is for the person."""

    def __init__(self, reason: str, words: str, other: OtherHermes | None = None):
        super().__init__(words)
        self.reason, self.other = reason, other


class OwnerStop(NamedTuple):
    """``gone`` (no owner process is left), ``replying`` (left alone), ``changed`` (another one is there now) or
    ``still_here`` (it did not leave)."""

    state: str
    chats: int = 0
    other_accounts: int = 0
    reason: str | None = None


def other_hermes(root: Path) -> OtherHermes | None:
    """The Hermes that runs the chats of ``root`` and that Eternia did not start; None: there is none."""

    from gateway.control_socket import query_gateway_control

    from agent_runtime.store import owner_work
    from agent_runtime.vocabulary import parent_watch  # no phone ships it, nor has another Hermes

    if (pid := _owner_pid(root, any_install=True)) is None:
        return None
    argv, env, _folder = _process(pid)
    on_demand = "--idle-exit" in argv
    # MUTATION: take every one that a client started and test_an_attach_says_who_else's terminal loses its gateway.
    if on_demand and (env or {}).get("HERMES_LAUNCHER_SPAWNED") == "1":
        return None
    said = {} if on_demand else query_gateway_control(root, "identify", timeout=2.0) or {}
    started_by = said.get("launch_supervisor") or said.get("supervisor") or "manual"
    if started_by == "systemd" and not _a_manager_keeps(pid, argv, env or {}):
        started_by = "manual"
    return OtherHermes("terminal" if started_by in _BY_A_PERSON else "service", pid, parent_watch.process_create_time(pid),
                       len(owner_work(root).chats))


def _a_manager_keeps(pid: int, argv: list[str], env: dict[str, str]) -> bool:
    """Whether somebody would start ``pid`` again when it ends. A Hermes names systemd as soon as anything above it ran in
    one of its units, as a desktop's terminal does, and most desktops' all do. What cannot be read says yes: a service
    that is ended by hand is back at once, and the person was told it stopped."""

    if "--external-supervisor" in argv or env.get("HERMES_S6_SUPERVISED_CHILD") or env.get("HERMES_GATEWAY_EXTERNAL_SUPERVISOR"):
        return True
    unit = _unit_of(pid) or ""
    if unit.endswith(".scope"):  # systemd only groups what others started there
        return False
    if not unit.endswith(".service") or not (main := _main_process(unit)):
        return True
    parent, has_terminal = _parent_and_terminal(pid)
    # Some desktops run their terminal as a service: that one is kept, not what a person typed in it.
    return main in (pid, parent) or not has_terminal


def _unit_of(pid: int) -> str | None:
    """Where in systemd's tree a process is (Linux)."""

    try:
        rows = [line.split(":", 2) for line in Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines()]
    except OSError:
        return None
    return next((row[2] for row in rows if len(row) == 3 and row[1] in ("", "name=systemd")), None)


def _main_process(unit: str) -> int | None:
    """The process whose end is the end of that service, asked of the systemd that runs it."""

    if sys.platform == "linux":  # no phone ships the call
        whose = ["--user"] if "/user@" in unit else []
        try:
            said = subprocess.run(["systemctl", *whose, "show", unit.rsplit("/", 1)[-1], "--property=MainPID", "--value"],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5.0)
            return int(said.stdout.strip() or 0) or None
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def _parent_and_terminal(pid: int) -> tuple[int | None, bool]:
    import psutil

    try:
        process = psutil.Process(pid)
        return process.ppid(), process.terminal() is not None
    except (psutil.Error, OSError, AttributeError):
        return None, False


def stop_other_hermes(root: Path, *, pid: int, started_at: float | None, force: bool = False) -> OwnerStop:
    """The person's word: end the Hermes :func:`other_hermes` named, and no other. Without ``force`` one that works is
    left alone and its chats are counted; with it a running reply is cut off."""

    from agent_runtime.store import owner_work

    there = other_hermes(root)
    if there is None:
        return OwnerStop("gone") if _owner_pid(root, any_install=True) is None else OwnerStop("changed")
    # MUTATION: stop whoever is there and test_only_the_hermes_the_person_saw_is_stopped ends another one.
    if (there.pid, there.started_at) != (pid, started_at):
        return OwnerStop("changed", there.chats)
    work = owner_work(root)
    if not force and work.busy:
        return OwnerStop("replying", len(work.chats)) if work.answered else OwnerStop("still_here", reason="owner_silent")
    if there.kind == "service":  # its manager starts it again unless it is the one who stops it
        ended = _stop_its_service(root) and _gone(pid, _ENDS_WITHIN_S)
    else:
        ended = _end_owner_now(root, pid)
    return OwnerStop("gone") if ended else OwnerStop("still_here", there.chats, reason="owner_did_not_leave")


def _stop_its_service(root: Path) -> bool:
    """``hermes gateway stop`` for the root, as the person would type it after Eternia asked them."""

    try:
        done = subprocess.run([sys.executable, "-m", "hermes_cli.main", "gateway", "stop", "--yes"],
                              env={**os.environ, "HERMES_HOME": str(root)}, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=_SERVICE_ENDS_WITHIN_S)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("the gateway's service could not be stopped: %s", type(exc).__name__)
        return False
    if done.returncode:
        logger.warning("the gateway's service did not stop: %s", (done.stdout + done.stderr).strip()[-500:])
    return done.returncode == 0


def hermes_inside_eternia(root: Path) -> int | None:
    """The process of the Eternia serve that runs the chats of ``root``; None: none does. Upstream knows a gateway by its
    command line, and this one's is the serve's."""

    from gateway.runtime_ownership import live_runtime_owner

    if not (root / "gateway.lock").exists() or (pid := live_runtime_owner(root)) in (None, os.getpid()):
        return None
    # MUTATION: answer any owner's and a terminal's own gateway is said to be Eternia's.
    return pid if {"harness", "serve"} <= set(_process(pid)[0]) else None


def _process(pid: int) -> tuple[list[str], dict[str, str] | None, str | None]:
    """A process's command line, environment and folder, as far as the system shows them."""
    import psutil

    try:
        process = psutil.Process(pid)
        return process.cmdline(), process.environ(), process.cwd()
    except (psutil.Error, OSError):
        return [], None, None


def _ask_to_leave(root: Path) -> bool:
    """Ask the owner to end once idle; True when it has nothing left to finish."""

    from gateway.control_socket import pause_gateway_for_update

    said = pause_gateway_for_update(root)
    return said is not None and not said.get("waiting_on")


def _gone(pid: int, within: float) -> bool:
    end = time.monotonic() + within
    while pid_alive(pid) is not False:
        if time.monotonic() >= end:
            return False
        time.sleep(0.1)
    return True


def stop_session_owner(root: Path, *, force: bool = False, every_account: bool = False) -> OwnerStop:
    """End the session owner of ``root``. Without ``force`` one that still works is left alone and only counted. With
    it a running reply gets :data:`REPLY_ENDS_WITHIN_S` to finish and then reads interrupted; queued messages wait for
    the next owner. ``every_account``: also the owners of this computer user's other data roots that run from this
    install, whose replies are only counted. A gateway a person or a service runs is counted but never stopped
    (``owner_not_ours``). Bounded: an owner that does not leave is said so."""

    from agent_runtime.store import owner_work

    mine, others = [root], _other_roots(root) if every_account else []
    owners = [(home, pid) for home in (*mine, *others) if (pid := _owner_pid(home, any_install=home == root))]
    # Those that run inside another serve end with it, which is not ours to do here.
    # MUTATION: leave them out and test_a_stop_counts_what_another_serve_runs replaces the files under a reply.
    inside = [home for home in (*mine, *others) if hermes_inside_eternia(home)]
    work = {home: owner_work(home) for home in (*(home for home, _pid in owners), *inside)}
    chats, elsewhere = (sum(len(work[home].chats) for home in homes if home in work) for homes in (mine, others))
    if not force and any(each.busy for each in work.values()):
        if any(not each.answered for each in work.values()):
            return OwnerStop("still_here", chats, elsewhere, "owner_silent")
        return OwnerStop("replying", chats, elsewhere)
    # MUTATION: stop every owner and test_a_gateway_a_person_started_is_counted_and_left_running reddens.
    ours = [(home, pid) for home, pid in owners if "--idle-exit" in _process(pid)[0]]
    for home, _pid in ours:
        _ask_to_leave(home)
    end = time.monotonic() + (REPLY_ENDS_WITHIN_S if force else _LEAVES_WITHIN_S)
    left = [(home, pid) for home, pid in ours
            if not _gone(pid, max(0.0, end - time.monotonic()) if work[home].answered else 0.0)]
    if force:
        left = [(home, pid) for home, pid in left if not _end_owner_now(home, pid)]
    if left or len(ours) < len(owners):
        return OwnerStop("still_here", chats, elsewhere, "owner_did_not_leave" if left else "owner_not_ours")
    return OwnerStop("gone", chats, elsewhere)


def _owner_pid(home: Path, *, any_install: bool) -> int | None:
    from gateway.status import live_gateway_pid_for_home
    from hermes_cli._startup_fast import project_root_str

    from agent_runtime.install_roots import same_path

    if not (home / "gateway.lock").exists() or (pid := live_gateway_pid_for_home(home)) in (None, os.getpid()):
        return None
    folder = _process(pid)[2]
    return pid if any_install or (folder is not None and same_path(folder, project_root_str())) else None


def _other_roots(root: Path) -> list[Path]:
    from agent_runtime.install_roots import base_root, namespaces_dir

    base = base_root(os.environ)
    try:
        found = [base, *sorted(path for path in namespaces_dir(os.environ, base).iterdir() if path.is_dir())]
    except OSError:
        found = [base]
    return [path for path in found if path.resolve() != root.resolve()]


def _end_owner_now(home: Path, pid: int) -> bool:
    """End it now, as ``hermes gateway stop`` does; one that no longer answers is ended by its process."""

    from gateway.status import get_process_start_time, terminate_pid
    from hermes_cli.gateway_runtime_replace import replace_incompatible_owner

    born = get_process_start_time(pid)
    if replace_incompatible_owner(home, deadline=time.monotonic() + _ENDS_WITHIN_S) is not None:
        try:
            terminate_pid(pid, force=True, expected_start_time=born)
        except OSError as exc:
            logger.warning("the session owner %s could not be ended: %s", pid, type(exc).__name__)
    return _gone(pid, 5.0)


@contextmanager
def no_new_owner(root: Path, *, every_account: bool = False) -> Iterator[None]:
    """While held, no client on this computer starts an owner for ``root``: upstream's own update marker."""

    from hermes_cli.update_lock import MARKER_NAME, UpdateLock

    held = [UpdateLock(path=path / MARKER_NAME) for path in (root, *(_other_roots(root) if every_account else ()))]
    try:
        for lock in held:
            lock.acquire()
        yield
    finally:
        for lock in held:
            lock.release()
