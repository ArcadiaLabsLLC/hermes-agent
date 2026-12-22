"""When an owed realm re-key runs, and what makes it wait (RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START).

Plan ``docs/agent-runtime-harness/planned/rejoin-fresh-realm-2026-11-12.md`` §5. ``agent_runtime.realm_rekey.realm_rekey``
owns the operation and trusts its caller for idle; this module is that caller, the only one. A re-key renames
folders a running turn has open and ids a running turn holds in memory, so it runs only when nothing is
running, from three triggers:

* **the leave and idle** — :func:`run_owed_rekeys` tries every journal that is ``owed`` or ``running``: at
  once when the member leaves (``realm_verbs.realm_mark_revoked``), whenever the serve's last turn ends
  (``turn_activity``'s idle boundary, :func:`listen_for_idle_rekeys`); a Work run is its agent's chat turn, so
  its end is that boundary too. While chats run on the session owner nothing here ends with them, nor with a
  helper's or scheduled work there: the serve's once-a-second pass asks again (:func:`retry_owed_rekeys`);
* **serve start** — the boot sweeps call it before the socket accepts and before the read model is first
  built, so a restarted serve never shows the old ids;
* **a re-join** — :func:`make_way_for_rejoin` runs it first for every granted realm, or refuses the adopt
  ``realm_busy``; a granted realm id still held by a server-less realm here (one left under a build that owed
  nothing) is owed and re-keyed aside in the same call — the collision re-check.

What makes it wait is one of :class:`RekeyBusy`, read in :func:`busy_fact`. Turns are counted serve-wide (no
run body has a cwd or an open file under a folder about to be renamed — what makes Windows safe); Work runs
only for the workspaces of the map. While it runs it holds the store's workspace-writer
lock, so no run body starts. A step the OS refuses (a folder another program holds open) leaves the journal
``running`` with the step named and reads as ``rename_blocked``; the next trigger runs it again.

An argv child never re-keys while a serve is live on the same store (``serve``): the serve does it.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import REKEY_JOURNAL_DIRNAME
from agent_runtime.realm_kit import RekeyState, read_rekey_journal
from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = [
    "REALM_BUSY_CODE",
    "RETRY_AFTER_MS",
    "RekeyAttempt",
    "RekeyBusy",
    "RekeyTrigger",
    "busy_fact",
    "finish_rekey_or_refuse",
    "listen_for_idle_rekeys",
    "make_way_for_rejoin",
    "pending_rekeys",
    "retry_owed_rekeys",
    "run_owed_rekeys",
    "set_serve_liveness",
    "try_rekey",
]

logger = logging.getLogger(__name__)

#: The ``RealmSyncError.code`` a re-join answers while an owed re-key cannot run. Retryable.
REALM_BUSY_CODE = "realm_busy"


class RekeyBusy(str, Enum):
    """Why an owed re-key is not running now — ``running`` on the ``realm_busy`` refusal."""

    TURN = "turn"
    WORK_RUN = "work_run"
    RENAME_BLOCKED = "rename_blocked"
    #: Asked of an argv child while a serve is live on this store: the serve runs it.
    SERVE = "serve"


class RekeyTrigger(str, Enum):
    LEAVE = "leave"
    IDLE = "idle"
    SERVE_START = "serve_start"
    REJOIN = "rejoin"


#: How long a client waits before asking again, by what is running.
RETRY_AFTER_MS: dict[RekeyBusy, int] = {
    RekeyBusy.TURN: 5_000, RekeyBusy.WORK_RUN: 30_000,
    RekeyBusy.RENAME_BLOCKED: 15_000, RekeyBusy.SERVE: 5_000,
}
#: How long the serve's pass leaves a re-key that failed for another reason than something running.
_FAILED_AGAIN_S = 60.0
#: When that pass next looks (``time.monotonic``), as the last try said.
_NEXT_PASS = {"at": 0.0}
register_process_state(__name__, lambda: _NEXT_PASS.update(at=0.0), holds=("_NEXT_PASS",))
_PENDING = frozenset({RekeyState.OWED.value, RekeyState.RUNNING.value})
#: One re-key attempt at a time in this process: the idle boundary and a re-join may meet.
_ATTEMPT_GATE = threading.Lock()


@dataclass(frozen=True)
class RekeyAttempt:
    """One try at one realm's re-key. ``busy`` is ``None`` when it ran (or had nothing to run)."""

    realm_id: str
    journal: dict[str, Any] | None
    busy: RekeyBusy | None = None

    @property
    def done(self) -> bool:
        return bool(self.journal) and self.journal.get("state") == RekeyState.DONE.value

    def refusal_details(self) -> dict[str, Any]:
        blocked = (self.journal or {}).get("blocked") or {}
        details = {"realm_id": self.realm_id, "running": self.busy.value, "retry_after_ms": RETRY_AFTER_MS[self.busy]}
        return {**details, "blocked_step": blocked["step"]} if blocked.get("step") else details


def pending_rekeys() -> list[str]:
    """The realms (by their id before the re-key) whose journal is ``owed`` or ``running``, oldest debt first."""
    directory = roots.store_root() / REKEY_JOURNAL_DIRNAME
    found = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            journal = json.loads(path.read_text(encoding="utf-8"))
            realm_id = str(journal["map"]["realm_old"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if journal.get("state") in _PENDING:
            found.append((str(journal.get("owed_at") or ""), realm_id))
    return [realm_id for _, realm_id in sorted(found)]


#: Asks "is a serve other than this process live on this store?"; set by the process entry (the serve's boot,
#: the argv realm verbs) through :func:`set_serve_liveness`. Unset, the answer is yes: the re-key waits for a
#: host that knows, and the serve's own trigger runs it.
_serve_liveness: Callable[[], bool] | None = None


def set_serve_liveness(probe: Callable[[], bool] | None) -> None:
    """Bind the probe the ``serve`` busy fact asks (``None`` unbinds it)."""
    global _serve_liveness
    _serve_liveness = probe


def _another_serve_is_live(_workspaces: set[str]) -> bool:
    probe = _serve_liveness
    return True if probe is None else bool(probe())


def _a_turn_is_running(_workspaces: set[str]) -> bool:
    from agent_runtime.chat_turn import agent_runs_in_flight
    from agent_runtime.chat_turn import chat_turns_accepted, chat_turns_admitted
    from agent_runtime.store import owner_work

    return bool(agent_runs_in_flight() or chat_turns_admitted() or chat_turns_accepted() or owner_work().busy)


def _a_work_run_is_open(workspaces: set[str]) -> bool:
    from agent_runtime.work import live_runs

    # A Work run is its agent's queued or running turn (or until-done goal) in the workspace, read from the chat.
    return any(run.workspace_id in workspaces for run in live_runs())


#: The busy facts, in the order they are asked. Each takes the workspace ids of the map (old and new).
BUSY_FACTS: tuple[tuple[RekeyBusy, Callable[[set[str]], bool]], ...] = (
    (RekeyBusy.SERVE, _another_serve_is_live),
    (RekeyBusy.TURN, _a_turn_is_running),
    (RekeyBusy.WORK_RUN, _a_work_run_is_open),
)


def busy_fact(mapping: dict[str, Any]) -> RekeyBusy | None:
    """What is running that the re-key of ``mapping`` must wait for, or ``None``. A fact that cannot be asked
    (a bundle that ships no Work) is not busy: the rename itself still refuses a folder in use."""
    workspaces = {*(mapping.get("workspaces") or {}), *(mapping.get("workspaces") or {}).values()}
    for fact, holds in BUSY_FACTS:
        try:
            if holds(workspaces):
                return fact
        except Exception:
            logger.debug("realm re-key: busy fact %s could not be asked", fact.value, exc_info=True)
    return None


def try_rekey(realm_id: str) -> RekeyAttempt:
    """Run, or finish, the owed re-key of ``realm_id`` (its id BEFORE the re-key) if nothing is running.
    A realm that owes none answers at once; a busy one answers why and is left as it was."""
    from contextlib import ExitStack

    from agent_runtime.store import workspace_writer_lock
    from agent_runtime.vocabulary import HarnessLockUnavailable
    from agent_runtime.realm_rekey.realm_rekey import rekey_realm
    from agent_runtime.realm_rekey.realm_rekey_agents import RekeyAgentBusy

    with _ATTEMPT_GATE, ExitStack() as held:
        journal = read_rekey_journal(realm_id)
        if journal is None or journal.get("state") not in _PENDING:
            return RekeyAttempt(realm_id, journal)
        try:
            held.enter_context(workspace_writer_lock())
        except HarnessLockUnavailable:  # a workspace writer (a checkpoint restore, an undo) or a starting run
            return RekeyAttempt(realm_id, journal, RekeyBusy.TURN)
        busy = busy_fact(journal["map"])
        if busy is None:
            try:
                return RekeyAttempt(realm_id, rekey_realm(realm_id))
            except RekeyAgentBusy:
                busy = RekeyBusy.TURN
            except OSError:
                busy = RekeyBusy.RENAME_BLOCKED
                logger.warning("realm re-key of %s: a step was refused by the OS; it is tried again", realm_id, exc_info=True)
        return RekeyAttempt(realm_id, read_rekey_journal(realm_id), busy)


def run_owed_rekeys(trigger: RekeyTrigger) -> list[RekeyAttempt]:
    """Try every owed or half-done re-key. Never raises: a failed one is logged and waits for the next trigger."""
    attempts = []
    for realm_id in pending_rekeys():
        try:
            attempt = try_rekey(realm_id)
        except Exception:
            logger.warning("realm re-key of %s failed (%s); it is tried again", realm_id, trigger.value, exc_info=True)
            continue
        attempts.append(attempt)
        logger.info("realm_rekey trigger=%s realm=%s state=%s busy=%s", trigger.value, realm_id,
                    (attempt.journal or {}).get("state"), attempt.busy.value if attempt.busy else "-")
    return attempts


def finish_rekey_or_refuse(realm_id: str) -> dict[str, Any] | None:
    """A re-join's first step for one granted realm: finish its owed re-key, or refuse ``realm_busy``
    (retryable; ``realm_id``, ``running``, ``retry_after_ms``). Returns the journal, ``None`` for a realm
    that never owed one."""
    from agent_runtime.realm_kit import RealmSyncError

    attempt = try_rekey(realm_id)
    if attempt.busy is not None:
        raise RealmSyncError(
            REALM_BUSY_CODE,
            "This realm's local copy is still taking its own ids; join again once what is running has finished.",
            retryable=True, safe_details=attempt.refusal_details(),
        )
    return attempt.journal


def make_way_for_rejoin(realm_ids: list[str]) -> list[str]:
    """Before a re-join adopts ``realm_ids`` (the realms the server grants): every one of them that this
    install still holds as a LOCAL realm takes its own ids first, so the adopt creates the server's realm
    fresh beside it. Refuses ``realm_busy`` — before anything is adopted — when one cannot run now. Returns
    the granted ids whose local copy was re-keyed in this call."""
    from agent_runtime.vocabulary import NotFound
    from agent_runtime.realm_rekey.realm_rekey import owe_rekey, restore_team_catalogues
    from agent_runtime.store import RealmStore

    moved = []
    for realm_id in realm_ids:
        journal = read_rekey_journal(realm_id)
        if journal is None or journal.get("state") not in _PENDING:
            try:
                held = RealmStore().get(realm_id)
            except NotFound:
                restore_team_catalogues(realm_id)  # re-keyed earlier (at the leave, or when idle): the id is free
                continue
            if held.server_id:
                continue  # still bound: a member who never left, or the fresh realm of an earlier re-join
            owe_rekey(realm_id, reason=RekeyTrigger.REJOIN.value)
        finish_rekey_or_refuse(realm_id)
        restore_team_catalogues(realm_id)
        moved.append(realm_id)
    return moved


#: The serve's request home, bound around a re-key the serve starts off a request (Lens and the shared skills
#: are read from the head home). ``None`` outside a serve: the process environment already names it.
_SERVE_HOME: list[Any] = [None]


def _run_idle() -> list[RekeyAttempt]:
    import contextlib

    from agent_runtime.install_roots import process_home_scope

    home = _SERVE_HOME[0]
    with process_home_scope(home) if home is not None else contextlib.nullcontext():
        return run_owed_rekeys(RekeyTrigger.IDLE)


def _on_turn_idle() -> None:
    """The serve's last turn just ended. Off the turn's thread: a re-key is seconds of renames and git."""
    if pending_rekeys():
        threading.Thread(target=_run_idle, name="harness-realm-rekey-idle", daemon=True).start()


def retry_owed_rekeys(in_background: Callable[..., Any]) -> None:
    """One look of the serve's pass while chats run on the session owner: what is owed is tried on a worker of
    ``in_background``, and again after what that try waits for (:data:`RETRY_AFTER_MS`)."""

    if time.monotonic() < _NEXT_PASS["at"] or not pending_rekeys():
        return
    _NEXT_PASS["at"] = time.monotonic() + _FAILED_AGAIN_S
    in_background(_run_pass)


def _run_pass() -> None:
    waits = [RETRY_AFTER_MS[attempt.busy] / 1000 for attempt in _run_idle() if attempt.busy is not None]
    again = min(waits) if waits else _FAILED_AGAIN_S if pending_rekeys() else 0.0
    _NEXT_PASS["at"] = time.monotonic() + again


def listen_for_idle_rekeys(*, home: Any = None) -> None:
    """The serve's idle trigger: every owed re-key is tried when the serve's last turn ends. ``home`` is the
    serve's request home."""
    from agent_runtime.chat_turn import register_turn_idle_listener

    _SERVE_HOME[0] = home
    register_turn_idle_listener(_on_turn_idle)
