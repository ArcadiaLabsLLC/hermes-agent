"""Which session owner may serve this data root, and how an outdated one leaves.

Upstream attaches to any running owner as it is, so an owner from before an update, or from before chats moved to
it, would go on running the old code. An attach here first compares the owner with this install: its commit, whether
it is from before every chat ran on the owner, its data folder, and the engine folders it was started with. An outdated
owner is asked to leave with upstream's own verb, which ends it once nothing runs and nothing is queued; it keeps that
request, so nobody asks a busy one again. Until then one that is only older, or on other engine folders, goes on
answering; one on the other route is refused in words, because the two routes may not mix.

Of two installs on one computer the newer one replaces the other's owner and the older one attaches: the owner's
commit time is kept beside it (:data:`RECORD`), and no owner is stopped within a minute of the last. Each install has
engine folders of its own, so only an owner started from this very install is compared by them.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.install_roots import owner_told_of_sign_ins
from agent_runtime.serve.lifecycle.owner_whole import ENGINES, PROBLEMS, WHOLE, missing_in
from agent_runtime.serve.registry.serve_liveness import pid_alive
from agent_runtime.vocabulary import HarnessLockUnavailable, hold_file_lock, read_json_dict, write_json_atomic

__layer__ = "lanes"
__all__ = ["ATTACH_SECONDS", "OwnerRefused", "OwnerStop", "answering_owner", "current_owner", "no_new_owner",
           "stop_session_owner"]

logger = logging.getLogger(__name__)

RECORD = "session-owner.json"
#: What an Eternia set for its owner while chats could still run on the serve; an owner older than that change and
#: without it does not settle an old chat it opens.
_ROUTE_ENV = "HERMES_SESSION_OWNER_CHATS"
#: An attach may wait for another one that is replacing the owner, a cold start included.
ATTACH_SECONDS = 90.0
_LEAVES_WITHIN_S = 15.0
_STOP_AGAIN_AFTER_S = 60.0
#: How long a forced stop lets a running reply finish before it ends it, and what the end itself may take.
REPLY_ENDS_WITHIN_S = 20.0
_ENDS_WITHIN_S = 20.0

_FINISHING = "Eternia is still finishing a reply it started before it was updated or restarted. Try again when it is done."
_NEWER = "A newer Eternia is running these chats on this computer. Update this one, or close the other."
_IN_PART = "The program that runs these chats started without a part of Eternia, so it was stopped. Try again."
_NOT_OURS = "A Hermes gateway you started yourself runs these chats. Stop it with: hermes gateway stop"


class OwnerRefused(RuntimeError):
    """This owner may not serve this Eternia now; ``reason`` is a word, the message is for the person."""

    def __init__(self, reason: str, words: str):
        super().__init__(words)
        self.reason = reason


class OwnerStop(NamedTuple):
    """``gone`` (no owner process is left), ``replying`` (left alone) or ``still_here`` (it did not leave)."""

    state: str
    chats: int = 0
    other_accounts: int = 0
    reason: str | None = None


class _Owner(NamedTuple):
    pid: int
    instance: str
    commit: str | None
    on_demand: bool  # a client started it and it ends by itself; one a person or a service runs is not ours to stop
    route: bool | None
    store: str | None
    whole: bool = True
    ours: bool | None = None  # started from this very install
    engines: frozenset[str] | None = None  # the engine folders it was started with
    #: What it says of its engines: ``({pack: folder}, {pack: why it is left out})``.
    uses: tuple[dict[str, str], dict[str, str]] | None = None


@owner_told_of_sign_ins()
def current_owner(home: Path) -> Any:
    """Upstream's ensure for the owner serving ``home``, an outdated one replaced first. Raises :class:`OwnerRefused`."""

    from hermes_cli.gateway_runtime import ensure_gateway_runtime
    from hermes_constants import get_default_hermes_root

    root = get_default_hermes_root(home=home)
    owner = answering_owner(root)
    if owner is not None and not _differs(root, owner):
        return ensure_gateway_runtime(home, idle_exit=True, sessions_only=True)
    try:
        with hold_file_lock(root / ".session-owner.lock", timeout_seconds=ATTACH_SECONDS):
            if (owner := answering_owner(root)) is not None and (differs := _differs(root, owner)):
                _replace(root, owner, differs)
            found = ensure_gateway_runtime(home, idle_exit=True, sessions_only=True)
            _keep(root, owner)
            _refuse_in_part(root)
    except HarnessLockUnavailable as exc:
        raise OwnerRefused("owner_changing", _FINISHING) from exc
    return found


def _refuse_in_part(root: Path) -> None:
    """A new owner that started in part is asked to leave at once, so the next attach starts another."""

    if (owner := answering_owner(root)) is None or _differs(root, owner) != "part":
        return
    why = missing_in(root)
    logger.error("session owner %s started without all of Eternia's part and is asked to leave: %s", owner.pid, why)
    if owner.on_demand and _ask_to_leave(root):
        _gone(owner.pid, _LEAVES_WITHIN_S)
    raise OwnerRefused("owner_in_part", f"{_IN_PART} ({why})")


def answering_owner(root: Path) -> _Owner | None:
    """The live owner that answers for ``root``; None when there is none to judge (absent, starting, silent)."""

    if not (root / "gateway.lock").exists():
        return None
    from gateway.control_socket import query_gateway_control

    said = query_gateway_control(root, "identify", timeout=2.0) or {}
    pid = said.get("pid")
    if not isinstance(pid, int):
        return None
    from hermes_cli._startup_fast import project_root_str

    from agent_runtime.install_roots import same_path
    from agent_runtime.providers import engine_folders

    argv, env, folder = _process(pid)
    instance, record = str(said.get("instance_id") or ""), read_json_dict(root / RECORD) or {}
    # A packaged owner names no commit (its stamp has none): what was kept beside it when it started does.
    commit = said.get("code_sha") or (record.get("commit") if record.get("instance") == instance else None)
    return _Owner(pid, instance, commit, "--idle-exit" in argv,
                  None if env is None else env.get(_ROUTE_ENV) == "1",
                  None if env is None else env.get("HERMES_AGENT_RUNTIME_ROOT") or str(root / "agent-runtime"),
                  said.get(WHOLE) is True,
                  None if folder is None else same_path(folder, project_root_str()),
                  None if env is None else engine_folders(env),
                  (said[ENGINES], said.get(PROBLEMS) or {}) if isinstance(said.get(ENGINES), dict) else None)


def _process(pid: int) -> tuple[list[str], dict[str, str] | None, str | None]:
    """A process's command line, environment and folder, as far as the system shows them."""
    import psutil

    try:
        process = psutil.Process(pid)
        return process.cmdline(), process.environ(), process.cwd()
    except (psutil.Error, OSError):
        return [], None, None


def _differs(root: Path, owner: _Owner) -> str:
    """``route`` (from before every chat ran on the owner, or another data folder), ``code`` (another version),
    ``part`` (this version, started without all of Eternia's part), ``engines`` (this version, on other engine folders
    than this process's), or nothing."""

    from agent_runtime.install_roots import roots, same_path
    from agent_runtime.providers import engine_folders

    another = _another_version(owner.commit)
    # MUTATION: ask for the variable whatever the version and an owner started by hand from this version is replaced.
    if owner.route is False and another and _older(owner, read_json_dict(root / RECORD) or {}):
        return "route"
    # MUTATION: drop the folder and test_an_owner_of_another_data_folder_is_replaced reddens.
    if owner.store is not None and not same_path(owner.store, roots.store_root()):
        return "route"
    if another:
        return "code"
    # MUTATION: leave it out and test_an_owner_that_started_in_part_is_not_attached_to reddens.
    if not owner.whole:
        return "part"
    # MUTATION: ask no install and test_two_installs_keep_their_own_engines's two take turns; compare nothing and
    # test_an_owner_on_other_engine_folders's stays on the old copy.
    if owner.ours and owner.engines is not None and owner.engines != engine_folders(os.environ):
        return "engines"
    return ""


def _commit_on_disk() -> str | None:
    """This install's version on disk, which is what a new owner would run, not the one this process started with."""
    from agent_runtime.build_identity import baked_sha
    from hermes_cli._startup_fast import project_root_str
    from hermes_cli.version_info import installed_commit_sha

    # MUTATION: drop the baked one and test_a_packaged_owner_is_replaced_after_the_app_was_updated keeps the old owner.
    return installed_commit_sha() or baked_sha(Path(project_root_str()))


def _another_version(commit: str | None) -> bool:
    from agent_runtime.build_identity import code_tree_unchanged
    from hermes_cli._startup_fast import project_root_str

    mine = _commit_on_disk()
    return mine is not None and commit != mine and not code_tree_unchanged(project_root_str(), commit, mine)


def _replace(root: Path, owner: _Owner, differs: str) -> None:
    """Have the outdated ``owner`` leave, or say why it stays: a return means attach to whatever is there now."""

    record = read_json_dict(root / RECORD) or {}
    route = differs in ("route", "part")
    if not _older(owner, record) and _another_version(owner.commit):
        # MUTATION: go on here and test_two_versions_do_not_stop_each_others_owner stops a third owner.
        return _stays(route, "owner_newer", _NEWER)
    if not owner.on_demand:
        return _stays(route, "owner_not_ours", _NOT_OURS)
    asked = record.get("asked") == owner.instance
    # The minute keeps two versions from taking turns. One install does not take turns with itself, and nobody would ask
    # about its engines later.
    # MUTATION: wait for it all the same and test_a_repair_within_a_minute keeps the old copy.
    if differs != "engines" and not asked and time.time() - float(record.get("asked_at") or 0) < _STOP_AGAIN_AFTER_S:
        return _stays(route, "owner_changing", _FINISHING)
    write_json_atomic(root / RECORD, {**record, "asked": owner.instance,
                                      "asked_at": record.get("asked_at") if asked else time.time()})
    logger.info("session owner %s is outdated (%s): asked to leave", owner.pid, differs)
    if _ask_to_leave(root) and _gone(owner.pid, _LEAVES_WITHIN_S):
        return None
    return _stays(route, "owner_finishing", _FINISHING)


def _stays(refuse: bool, reason: str, words: str) -> None:
    if refuse:
        raise OwnerRefused(reason, words)


def _older(owner: _Owner, record: dict[str, Any]) -> bool:
    """Whether this install is the newer of the two. An owner that no Eternia recorded counts as older, and so does one
    started from this very folder: it was updated in place."""

    from hermes_cli._startup_fast import project_root_str

    recorded = record.get("instance") == owner.instance
    if recorded and record.get("install") == project_root_str():
        return True
    theirs = _commit_time(owner.commit) or (record.get("commit_time") if recorded else None)
    mine = _commit_time(_commit_on_disk())
    if theirs is None or mine is None:
        return not recorded
    return mine > theirs


def _commit_time(commit: str | None) -> int | None:
    import subprocess

    from agent_runtime.vocabulary import git_command

    from hermes_cli._startup_fast import project_root_str
    from hermes_cli.version_info import get_code_identity

    if commit is None:
        return None
    known = get_code_identity()
    if known["sha"] == commit:
        return known["commit_date"]
    try:
        said = subprocess.run([git_command(), "-C", project_root_str(), "show", "-s", "--format=%ct", commit, "--"],
                              capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
        return int(said.stdout) if said.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _keep(root: Path, before: _Owner | None) -> None:
    """Keep the version of an owner this install runs too, for an install that cannot read it from its own history and
    for one whose owner names none. One that was not there ``before`` was started from this install."""

    from hermes_cli._startup_fast import project_root_str

    if (owner := answering_owner(root)) is None:
        return
    started = before is None or owner.instance != before.instance
    commit = owner.commit or (_commit_on_disk() if started else None)
    if _another_version(commit):
        return
    record = read_json_dict(root / RECORD) or {}
    if not started and record.get("instance") == owner.instance:
        return  # kept when it started
    write_json_atomic(root / RECORD, {**record, "instance": owner.instance, "commit": commit,
                                      "commit_time": _commit_time(commit),
                                      "install": project_root_str() if started else None})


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
    work = {home: owner_work(home) for home, _pid in owners}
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

    if not (home / "gateway.lock").exists() or (pid := live_gateway_pid_for_home(home)) is None:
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
