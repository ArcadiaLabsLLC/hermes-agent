"""Clone a slot and run an owner's setup step — as VISIBLE background work (row H11).

Plan ``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md`` §3.5 (OWNER calls
8b, 8d). Both verbs spawn through ``process_registry.spawn_local`` as background processes, so
each is a ``terminal`` row with a tail, a completion and a Stop — never a foreground call that
holds the request open.

* **Clone** (``runtime.workspace.slot.clone``): ``git clone --branch <default_branch> --
  <clone_url> <dest_path>``. **Authentication is the machine's own git** (call 8b): hermes
  passes no credential, holds none and does not reuse the realm's ``RealmSyncCredential``
  seam — the child gets exactly one variable from hermes, ``GIT_TERMINAL_PROMPT=0``, so a
  missing sign-in FAILS (``clone_auth_required``, redacted stderr as evidence) instead of
  waiting forever on a prompt no one can see. On exit 0 the slot is bound (``slot.bind`` —
  which re-reports) and the run is ``succeeded``.
* **Run step** (``runtime.workspace.recipe.run_step``): the repository recipe's install script
  for this platform (``.eternia/setup/``), ONLY on this explicit
  request carrying the ``sha256`` of the text the person was shown (``script_changed``
  otherwise) — nothing runs after a clone, a bind or a read on its own — in the slot's checkout
  with its environment overlay, through ``host_tools.script_shell``. On exit the slot is re-reported.

**A device that starts no process** (``realm_sync.git_backend: dulwich``, the bundled phone) clones IN
PROCESS through the realm-sync port (``realm_git.git_plumbing.sync_git``), on a thread of its own, and records the
same run row (``in_process: true``, no ``work_id``): a phone cannot spawn ``git``, and a clone there is
how a project gets onto it (Eternia row ``MC-PHONE-FILES-A-PHONE-KEEPS-PROJECT-FOLDERS-IN-ITS-NAMESPACE``).
The port passes no credential either; a public repository is what a phone clones today.

* **Create** (``runtime.workspace.slot.create``): a LOCAL slot (no clone URL) gets a new folder in the
  Harness's own folder (``workspace_slot_clone_home.default_project_path``), made a git repository through
  the same port, and is bound here. No path is taken from the caller.

Endings are settled by a watcher thread per run and, idempotently, by :func:`settle_runs`
(called before ``recipe.show`` answers), so a serve restart mid-run still settles from the
registry's persisted completion — or reads ``lost`` when the registry no longer knows it.
A replayed request (``issued_at`` not newer than the step's last run) is refused
``stale_request``; a step already running is refused ``step_running``.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from agent_runtime.vocabulary import git_command
from agent_runtime.workspaces.slots.workspace_slot_recipe import CLONE_STEP_ID, url_carries_credential
from agent_runtime.workspaces.slots.workspace_slot_runs import LOCK, RUN_ENDED, RUN_FAILED, RUN_KIND_CLONE, RUN_KIND_COMMAND, RUN_LOST, RUN_RUNNING, RUN_STOPPED, RUN_SUCCEEDED, all_runs, latest_runs, record_run, update_run
from agent_runtime.workspaces.slots.workspace_slot_fills import bound_path
from agent_runtime.workspaces.slots.workspace_slot_here import bind
from agent_runtime.workspaces.slots.workspace_slots import REASON_CLONE_URL_CARRIES_CREDENTIAL, REASON_INVALID_DECLARATION, REASON_INVALID_PATH, REASON_SLOT_NOT_DECLARED, SlotRefused, resolve_slot, stamp_epoch

__layer__ = "lanes"

logger = logging.getLogger(__name__)

REASON_SLOT_ALREADY_BOUND = "slot_already_bound"
REASON_DEST_NOT_EMPTY = "dest_not_empty"
REASON_UNKNOWN_STEP = "unknown_step"
REASON_STEP_NOT_RUNNABLE = "step_not_runnable"
#: A ``repo.local`` slot (the Work default brain) has no remote to clone from.
REASON_SLOT_LOCAL_ONLY = "slot_local_only"
REASON_STEP_RUNNING = "step_running"
#: Create makes a LOCAL slot's folder; a slot with a clone URL is cloned (Set up), never made empty.
REASON_SLOT_HAS_REPOSITORY = "slot_has_repository"
#: This device's git backend could not be read or is not shipped (``realm_git.git_plumbing.sync_git_backend``).
REASON_GIT_UNAVAILABLE = "git_unavailable"
REASON_STALE_REQUEST = "stale_request"
#: The install script's text differs from the one the person was shown (its ``sha256``).
REASON_SCRIPT_CHANGED = "script_changed"

END_CLONE_AUTH_REQUIRED = "clone_auth_required"
END_CLONE_REPOSITORY_NOT_FOUND = "clone_repository_not_found"
END_CLONE_FAILED = "clone_failed"
END_COMMAND_FAILED = "command_failed"
END_BIND_REFUSED = "bind_refused"
END_RUN_LOST = "run_lost"
END_STOPPED = "stopped"

#: The ONLY variable hermes hands a clone: fail a missing sign-in instead of prompting.
CLONE_ENV = {"GIT_TERMINAL_PROMPT": "0"}
#: How often a watcher looks at its run; the registry's own reader moves it to finished.
WATCH_INTERVAL_SECONDS = 0.5
#: Evidence bound: the last lines of the run's tail, redacted.
EVIDENCE_LINES = 8
EVIDENCE_CHARS = 800

_BRANCH_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")
#: git's own words for "the server wants a credential you did not give it".
_AUTH_MARKERS = (
    "terminal prompts disabled", "could not read username", "could not read password", "authentication failed",
    "permission denied (publickey", "http basic: access denied", "invalid username or password",
    "returned error: 401", "returned error: 403",
)
_NOT_FOUND_MARKERS = ("repository not found", "does not appear to be a git repository", "returned error: 404")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def spawning_registry() -> Any:
    from terminal_backends.process_registry import process_registry

    return process_registry


def _spawn(registry: Any, argv: list[str], *, cwd: str, env_vars: dict[str, str]) -> Any:
    """Start *argv* as background work of the chat whose turn asks for it, and of no chat outside a turn."""

    from gateway.session_context import bound_session_env, scoped_current_session_id, session_context_engaged

    chat = bound_session_env("HERMES_SESSION_ID") if session_context_engaged() else None
    with scoped_current_session_id(chat):
        return registry.spawn_local(shlex.join(argv), cwd=cwd, env_vars=env_vars, persist_on_release=True)


def redacted_tail(text: Any) -> str:
    """The last lines of a run's output with every URL's userinfo, bearer and secret masked."""

    from agent_runtime.vocabulary import mask_secret_lines, redact_transport_text

    lines = [line for line in str(text or "").splitlines() if line.strip()][-EVIDENCE_LINES:]
    out = mask_secret_lines(redact_transport_text("\n".join(lines)))
    return out[-EVIDENCE_CHARS:]


def classify_clone_failure(output: str) -> str:
    """``clone_auth_required`` / ``clone_repository_not_found`` / ``clone_failed`` from git's own words."""

    lowered = str(output or "").lower()
    if any(marker in lowered for marker in _AUTH_MARKERS):
        return END_CLONE_AUTH_REQUIRED
    if any(marker in lowered for marker in _NOT_FOUND_MARKERS):
        return END_CLONE_REPOSITORY_NOT_FOUND
    return END_CLONE_FAILED


# ── guards shared by both verbs ──────────────────────────────────────────────


def _guard_replay(workspace_id: str | None, slot: str, step_id: str, issued_at: str) -> None:
    held = latest_runs(workspace_id, slot).get(step_id)
    if held is None:
        return
    if held.get("status") == RUN_RUNNING:
        raise SlotRefused(REASON_STEP_RUNNING, f"{slot}/{step_id} is already running ({held.get('work_id')})")
    if (stamp_epoch(issued_at) or 0.0) <= (stamp_epoch(held.get("issued_at")) or 0.0):
        raise SlotRefused(REASON_STALE_REQUEST, f"{slot}/{step_id} already ran for a request issued at {held.get('issued_at')}")


def _start(run: dict[str, Any], session: Any, registry: Any, watch: bool) -> dict[str, Any]:
    run = record_run({**run, "run_id": session.id, "session_id": session.id, "work_id": f"terminal:{session.id}",
                      "status": RUN_RUNNING, "reason": None, "evidence": None, "exit_code": None, "ended_at": None})
    if watch:
        threading.Thread(target=watch_run, args=(session.id, registry), daemon=True,
                         name=f"slot-run-{session.id}").start()
    return run


# ── Clone ────────────────────────────────────────────────────────────────────


def clone_argv(slot: dict[str, Any], dest: Path) -> list[str]:
    repo = slot.get("repo") or {}
    url, branch = str(repo.get("clone_url") or ""), str(repo.get("default_branch") or "main")
    if url_carries_credential(url):
        raise SlotRefused(REASON_CLONE_URL_CARRIES_CREDENTIAL, "the declared clone URL carries userinfo; hermes passes none")
    if not _BRANCH_RE.match(branch):
        raise SlotRefused(REASON_INVALID_DECLARATION, f"{branch!r} is not a branch name")
    return [git_command(), "clone", "--branch", branch, "--", url, str(dest)]


def _declared(workspace_id: str | None, slot: str):
    resolved = resolve_slot(workspace_id, slot)
    if resolved is None:
        raise SlotRefused(REASON_SLOT_NOT_DECLARED, f"{workspace_id} declares no slot {slot!r}")
    return resolved


#: Run ids whose in-process clone thread is alive in THIS serve; one not here is ``lost`` (the serve restarted).
_IN_PROCESS_RUNS: set[str] = set()


def _clones_in_process() -> bool:
    """True where this device starts no process: its realm-sync git is the pure-Python one."""

    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_git import SyncGitBackend, sync_git_backend

    try:
        return sync_git_backend() is SyncGitBackend.DULWICH
    except RealmSyncError as exc:
        raise SlotRefused(REASON_GIT_UNAVAILABLE, exc.code) from exc


def _port(folder: Path):
    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_git import sync_git

    try:
        return sync_git(folder)
    except RealmSyncError as exc:
        raise SlotRefused(REASON_GIT_UNAVAILABLE, exc.code) from exc


def _finish_in_process_clone(run_id: str, url: str, dest: Path) -> dict[str, Any] | None:
    """Clone ``url`` into ``dest`` through the port, then end the run: bound here on success."""

    from agent_runtime.realm_kit import RealmSyncError

    try:
        try:
            _port(dest).clone(url, None)
        except (RealmSyncError, SlotRefused) as exc:
            detail = str((getattr(exc, "safe_details", None) or {}).get("stderr") or getattr(exc, "code", "")
                         or getattr(exc, "reason", ""))
            ending = {"status": RUN_FAILED, "reason": classify_clone_failure(detail), "evidence": redacted_tail(detail)}
        else:
            with LOCK:
                run = next((r for r in all_runs() if r.get("run_id") == run_id), None) or {}
            # The same ending a spawned clone's exit 0 gets: bound, or why the bind was refused.
            ending = _ending({**run, "kind": RUN_KIND_CLONE}, _Exited(0))
    except Exception as exc:  # health: allow BLE001 -- a clone thread never takes serve down; the run says it failed
        logger.exception("in-process clone %s failed", run_id)
        ending = {"status": RUN_FAILED, "reason": END_CLONE_FAILED, "evidence": type(exc).__name__}
    try:
        return update_run(run_id, ended_at=_now(), **ending)
    finally:  # only once the ending is written: a settle in between would read the run lost
        _IN_PROCESS_RUNS.discard(run_id)


class _Exited:
    """An ended in-process run, read by :func:`_ending` like a registry session."""

    output_buffer = ""
    completion_reason = "exited"

    def __init__(self, code: int) -> None:
        self.exit_code = code


def _clone_in_process(workspace_id: str | None, slot: str, declared: dict[str, Any], dest: Path, *,
                      issued_at: str, watch: bool) -> dict[str, Any]:
    argv = clone_argv(declared, dest)  # the same refusals: a credential in the URL, a bad branch name
    url = str((declared.get("repo") or {}).get("clone_url") or "")
    run_id = f"clone_{uuid.uuid4().hex[:16]}"
    with LOCK:
        _guard_replay(workspace_id, slot, CLONE_STEP_ID, issued_at)
        dest.parent.mkdir(parents=True, exist_ok=True)
        run = record_run({"workspace_id": workspace_id, "slot": slot, "step_id": CLONE_STEP_ID, "kind": RUN_KIND_CLONE,
                          "dest_path": str(dest), "issued_at": issued_at, "started_at": _now(), "run_id": run_id,
                          "session_id": None, "work_id": None, "in_process": True, "status": RUN_RUNNING,
                          "reason": None, "evidence": None, "exit_code": None, "ended_at": None})
        _IN_PROCESS_RUNS.add(run_id)
    if watch:
        threading.Thread(target=_finish_in_process_clone, args=(run_id, url, dest), daemon=True,
                         name=f"slot-clone-{run_id}").start()
    else:  # the CLI waits in-line, as it does for a spawned clone
        run = _finish_in_process_clone(run_id, url, dest) or run
    return {"slot": slot, "run": run, "argv": argv}


def clone_slot(workspace_id: str | None, slot: str, dest_path: str, *, issued_at: str, registry: Any = None,
               watch: bool = True) -> dict[str, Any]:
    """Spawn the clone of ``slot`` into ``dest_path`` as a background terminal row; success binds it here.

    On a device that starts no process the clone runs in process instead (:func:`_clone_in_process`)."""

    resolved = _declared(workspace_id, slot)
    slot, declared = resolved.slot, resolved.declaration
    if (declared.get("repo") or {}).get("local") is True:
        raise SlotRefused(REASON_SLOT_LOCAL_ONLY, f"{slot} is a local slot with no clone URL; it lives on one machine")
    held = bound_path(slot, workspace_id=workspace_id)
    if held is not None and held.is_dir():
        raise SlotRefused(REASON_SLOT_ALREADY_BOUND, f"{slot} is bound here at {held}; Locate rebinds it")
    dest = Path(str(dest_path or "")).expanduser()
    if not dest.is_absolute():
        raise SlotRefused(REASON_INVALID_PATH, "a clone lands at an ABSOLUTE local path")
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise SlotRefused(REASON_DEST_NOT_EMPTY, f"{dest} exists and is not an empty directory")
    # MUTATION: drop this arm and a phone's Set up spawns git, which it cannot
    # (test_workspace_slot_create: test_a_device_without_processes_clones_in_process_and_binds).
    if registry is None and _clones_in_process():
        return _clone_in_process(workspace_id, slot, declared, dest, issued_at=issued_at, watch=watch)
    argv = clone_argv(declared, dest)
    with LOCK:
        _guard_replay(workspace_id, slot, CLONE_STEP_ID, issued_at)
        registry = registry or spawning_registry()
        dest.parent.mkdir(parents=True, exist_ok=True)  # a default clone folder's realm folder may not exist yet
        session = _spawn(registry, argv, cwd=str(dest.parent), env_vars=dict(CLONE_ENV))
        run = _start({"workspace_id": workspace_id, "slot": slot,
                      "step_id": CLONE_STEP_ID, "kind": RUN_KIND_CLONE,
                      "dest_path": str(dest), "issued_at": issued_at, "started_at": _now()}, session, registry, watch)
    return {"slot": slot, "run": run, "argv": argv}


# ── Create ───────────────────────────────────────────────────────────────────


def create_slot(workspace_id: str | None, slot: str, *, issued_at: str) -> dict[str, Any]:
    """Make a LOCAL slot's folder in the Harness's own folder, a git repository, and bind it here.

    The folder is the Harness's choice (``default_project_path``), never the caller's. Refused for a slot
    with a clone URL (``slot_has_repository``: Set up clones it) and for one already bound here."""

    from agent_runtime.workspaces.slots.workspace_slot_clone_home import default_project_path

    resolved = _declared(workspace_id, slot)
    slot, declared = resolved.slot, resolved.declaration
    if (declared.get("repo") or {}).get("local") is not True:
        raise SlotRefused(REASON_SLOT_HAS_REPOSITORY, f"{slot} names a repository; Set up clones it")
    held = bound_path(slot, workspace_id=workspace_id)
    if held is not None and held.is_dir():
        raise SlotRefused(REASON_SLOT_ALREADY_BOUND, f"{slot} is bound here at {held}; Locate rebinds it")
    with LOCK:
        dest = default_project_path(str(workspace_id), slot)
        dest.mkdir(parents=True, exist_ok=True)
        _port(dest).init()
        return bind(str(workspace_id), slot, str(dest), issued_at=issued_at)


# ── Run step ─────────────────────────────────────────────────────────────────


def run_step(workspace_id: str | None, slot: str, step_id: str, *, sha256: str, issued_at: str, registry: Any = None,
             watch: bool = True) -> dict[str, Any]:
    """Run the repository recipe's install script for this platform, on THIS explicit request only.

    ``sha256`` is the hash of the text the person was shown (``recipe.script``): a script that
    changed since is refused ``script_changed`` and nothing spawns. The run is a visible
    background process in the slot's checkout, under its environment overlay.
    """

    from agent_runtime.vocabulary import script_shell
    from agent_runtime.workspaces.slots.workspace_slot_overlay import SlotBinding, overlay_for
    from agent_runtime.workspaces.slots.workspace_slot_recipe_store import SCRIPT_ITEM_ID, bound_recipe
    from agent_runtime.workspaces.slots.workspace_slot_repo_recipe import read_script

    slot = _declared(workspace_id, slot).slot
    if step_id == CLONE_STEP_ID:
        raise SlotRefused(REASON_STEP_NOT_RUNNABLE, f"{step_id} is the clone step; Clone runs it")
    if step_id != SCRIPT_ITEM_ID:
        raise SlotRefused(REASON_UNKNOWN_STEP, f"{slot} has no step {step_id!r}; the install script is {SCRIPT_ITEM_ID!r}")
    path, read = bound_recipe(workspace_id, slot)
    shown = read_script(path, read.recipe)
    if shown is None:
        raise SlotRefused(REASON_UNKNOWN_STEP, f"{slot}'s {read.platform} recipe names no install script")
    if not sha256 or shown["sha256"] != sha256:
        raise SlotRefused(REASON_SCRIPT_CHANGED, f"{shown['path']} changed since it was shown; read it again")
    overlay = overlay_for(SlotBinding(str(workspace_id or ""), slot, str(path)))
    argv = script_shell(path / shown["path"])
    with LOCK:
        _guard_replay(workspace_id, slot, step_id, issued_at)
        registry = registry or spawning_registry()
        session = _spawn(registry, argv, cwd=str(path), env_vars=overlay.apply({"PATH": os.environ.get("PATH", "")}))
        run = _start({"workspace_id": workspace_id, "slot": slot, "step_id": step_id, "kind": RUN_KIND_COMMAND,
                      "cwd_slot": slot, "sha256": sha256, "env_source": overlay.env_source, "issued_at": issued_at,
                      "started_at": _now()}, session, registry, watch)
    return {"slot": slot, "step_id": step_id, "run": run, "argv": argv, "env_source": overlay.env_source}


# ── settling ─────────────────────────────────────────────────────────────────


def _rereport(run: dict[str, Any]) -> None:
    from agent_runtime.workspaces.slots.workspace_slots_probe import report

    try:
        report(run["workspace_id"])
    except SlotRefused as exc:  # no machine identity: the run still settles
        logger.warning("slot run settled but the re-report was refused: %s", exc.reason)


def _ending(run: dict[str, Any], session: Any) -> dict[str, Any]:
    if session is None:
        return {"status": RUN_LOST, "reason": END_RUN_LOST, "evidence": "the process registry no longer knows this run"}
    tail = getattr(session, "output_buffer", "")
    if getattr(session, "completion_reason", "exited") == "killed":
        return {"status": RUN_STOPPED, "reason": END_STOPPED, "evidence": redacted_tail(tail)}
    code = getattr(session, "exit_code", None)
    if code == 0 and run.get("kind") == RUN_KIND_CLONE:
        try:
            bound = bind(run["workspace_id"], run["slot"], run["dest_path"], issued_at=_now())
        except SlotRefused as exc:
            return {"status": RUN_FAILED, "reason": END_BIND_REFUSED, "evidence": exc.reason, "exit_code": 0}
        return {"status": RUN_SUCCEEDED, "exit_code": 0, "warnings": bound.get("warnings") or []}
    if code == 0:
        _rereport(run)
        return {"status": RUN_SUCCEEDED, "exit_code": 0}
    reason = classify_clone_failure(tail) if run.get("kind") == RUN_KIND_CLONE else END_COMMAND_FAILED
    if run.get("kind") == RUN_KIND_COMMAND:
        _rereport(run)
    return {"status": RUN_FAILED, "reason": reason, "exit_code": code, "evidence": redacted_tail(tail)}


def settle_run(run_id: str, registry: Any = None) -> dict[str, Any] | None:
    """End ``run_id`` from its registry session when it has exited; idempotent, first settler wins."""

    with LOCK:
        run = next((r for r in all_runs() if r.get("run_id") == run_id), None)
        if run is None or run.get("status") in RUN_ENDED:
            return run
        if run.get("in_process"):
            # Its own thread ends it; one this serve no longer runs was cut off by a restart.
            # MUTATION: settle an in-process run through the registry and a live phone clone reads lost
            # (test_workspace_slot_create: test_a_running_in_process_clone_is_not_settled_as_lost).
            if run_id in _IN_PROCESS_RUNS:
                return run
            return update_run(run_id, ended_at=_now(), **_ending(run, None))
        session = (registry or spawning_registry()).get(str(run.get("session_id")))
        if session is not None and not getattr(session, "exited", False):
            return run
        return update_run(run_id, ended_at=_now(), **_ending(run, session))


def settle_runs(workspace_id: str | None = None, registry: Any = None) -> list[dict[str, Any]]:
    """Settle every still-running run (of one workspace, or all) this machine recorded."""

    return [settle_run(str(run["run_id"]), registry) for run in all_runs()
            if run.get("status") == RUN_RUNNING and workspace_id in (None, run.get("workspace_id"))]


def show_recipe(workspace_id: str) -> dict[str, Any]:
    """Settle runs missed by a watcher before reading the reports they may update."""
    from agent_runtime.workspaces.slots.workspace_slot_recipe_store import read_recipe_checklist

    settle_runs(workspace_id)
    return read_recipe_checklist(workspace_id)


def watch_run(run_id: str, registry: Any, *, interval: float = WATCH_INTERVAL_SECONDS,
              wait: Callable[[float], Any] | None = None) -> dict[str, Any] | None:
    """Settle ``run_id`` as soon as it ends (the serve watcher thread; the CLI calls it in-line)."""

    pause = wait or threading.Event().wait
    while True:
        try:
            run = settle_run(run_id, registry)
        except Exception:  # a watcher never takes serve down; settle_runs still answers on read
            logger.exception("slot run watcher failed for %s", run_id)
            return None
        if run is None or run.get("status") in RUN_ENDED:
            return run
        pause(interval)


__all__ = [
    "CLONE_ENV",
    "classify_clone_failure",
    "clone_argv",
    "clone_slot",
    "create_slot",
    "redacted_tail",
    "run_step",
    "settle_run",
    "settle_runs",
    "show_recipe",
    "watch_run",
]
