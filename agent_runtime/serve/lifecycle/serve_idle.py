"""Automatic maintenance may claim idle, never turn active work into a drain.

**What holds an idle drain is a TURN, not a request.** A chat turn, a long
run and a discussion round each refuse the claim;
a read, a status call, a prewarm or the very request whose arrival made the
launcher attach do not. Those finish inside the drain — it closes admission
and waits for every in-flight request before the process exits — so refusing
them only deferred a stale-code restart by the launcher's whole recheck
interval (2026-10-08: attach at 04:25:14, drain at 04:26:05). A cron job
running in this process holds it too: it runs on the scheduler's own pool,
outside every turn table, so only ``cron.scheduler.get_running_job_ids()``
sees it (upstream's gateway drain reads the same set); a fire of the serve's own
scheduler still on its root's send queue holds it the same way (``scheduled_turn``), and so does a
platform message the messaging bridge queued (``messaging_turn``). The refusal
names WHICH hold answered, so the launcher reads the reason and never guesses
at idleness from a ``work`` count.

A reply on the session owner runs in another process, so the owner is asked (:func:`read_owner_hold`): one that runs
a chat, or gives no answer, holds as ``chat_turn``. A person's restart is held by a silent owner for
:data:`SILENT_OWNER_HOLDS_S` only; then it goes through, and the drain says a reply may be cut off.
"""
from __future__ import annotations

import sys
import time
from contextlib import nullcontext
from enum import Enum
from typing import Any, Iterable, NamedTuple

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.discussions import DiscussionError

__layer__ = "lanes"

__all__ = ["IdleDrainHold", "OwnerHold", "SILENT_OWNER_HOLDS_S", "claim_idle_drain", "claim_restart_drain", "idle_hold",
           "native_pending_count", "read_owner_hold"]

SILENT_OWNER_HOLDS_S = 60.0


class OwnerHold(NamedTuple):
    """What the session owner said last: a chat runs there, or since when (monotonic) it gives no answer."""

    replying: bool = False
    silent_since: float | None = None

    @property
    def holds(self) -> bool:
        return self.replying or self.silent_since is not None

    @property
    def silent_too_long(self) -> bool:
        return self.silent_since is not None and time.monotonic() - self.silent_since >= SILENT_OWNER_HOLDS_S


def read_owner_hold(last: OwnerHold) -> OwnerHold:
    """Ask the owner (up to two seconds when it is silent, so never under the admission lock). Nothing is asked where
    this Eternia's chats do not run on it."""

    from agent_runtime.install_roots import session_owner_chats
    from agent_runtime.store import owner_work

    if not session_owner_chats():
        return OwnerHold()
    work = owner_work()
    if work.answered:
        return OwnerHold(replying=bool(work.chats))
    return OwnerHold(silent_since=last.silent_since or time.monotonic())


class IdleDrainHold(str, Enum):
    """Why an idle-drain claim was refused — the ``held_by`` of the refusal."""

    CHAT_TURN = "chat_turn"
    LONG_RUN = "long_run"
    DISCUSSION = "discussion"
    CRON_JOB = "cron_job"
    SCHEDULED_TURN = "scheduled_turn"
    MESSAGING_TURN = "messaging_turn"
    UNREADABLE = "unreadable"

    @property
    def reason(self) -> str:
        """The refusal's ``reason`` word, unchanged for older clients."""
        return "unavailable" if self is IdleDrainHold.UNREADABLE else "busy"


def claim_restart_drain(inflight: Iterable[Any], owner: OwnerHold = OwnerHold()) -> IdleDrainHold | None:
    """A drain for restart waits only on a chat turn; called under the serve admission lock."""
    # MUTATION: drop silent_too_long and test_a_silent_session_owner_holds_a_restart_for_a_minute_only reddens.
    if any(item.is_chat_turn for item in inflight) or (owner.holds and not owner.silent_too_long):
        return IdleDrainHold.CHAT_TURN
    return None


def idle_hold(session: Any, owner: OwnerHold = OwnerHold()) -> IdleDrainHold | None:
    """THE idle answer: what holds this serve busy, or ``None`` when it is idle. A read, called under the serve
    admission lock: the idle drain claims on it (:func:`claim_idle_drain`) and the liveness pump's ``busy``
    frame carries it as ``held_by`` (``serve_busy.busy_frame``), so the busy light goes out exactly when a
    restart ``--if-idle`` would be let through. Discussion ownership that cannot be read holds it as ``unreadable``."""
    items = list(session.inflight.values())
    if owner.holds or any(getattr(item, "is_chat_turn", False) for item in items):
        return IdleDrainHold.CHAT_TURN
    if any(getattr(item, "is_long_run", False) for item in items):
        return IdleDrainHold.LONG_RUN
    held = _cron_job_hold() or _queued_turn_hold()
    if held is not None:
        return held
    owner = session.discussion_owner
    if owner is None:
        return None
    try:
        pending = owner.pending_count()
    except Exception:
        return IdleDrainHold.UNREADABLE  # unreadable ownership cannot prove idle
    # MUTATION: drop this check and test_the_idle_edge_waits_for_every_hold reddens (a discussion round reads idle).
    return IdleDrainHold.DISCUSSION if pending else None


def claim_idle_drain(session: Any, owner: OwnerHold = OwnerHold()) -> IdleDrainHold | None:
    """Called under the serve admission lock: :func:`idle_hold`, then the discussion owner fences its own."""
    hold = idle_hold(session, owner)
    if hold is not None:
        return hold
    try:
        discussion = session.discussion_owner
        # Lock order: serve admission -> discussions.
        with discussion.idle_drain() if discussion is not None else nullcontext():
            pass
    except DiscussionError as exc:
        return IdleDrainHold.DISCUSSION if exc.reason == "busy" else IdleDrainHold.UNREADABLE
    except Exception:
        return IdleDrainHold.UNREADABLE
    return None


def _cron_job_hold() -> IdleDrainHold | None:
    """A cron run in THIS process (a manual ``cronjob_manage run`` on its background pool, or an
    in-process ticker) holds the drain. Never imports the scheduler: unloaded, no run can exist."""
    scheduler = sys.modules.get("cron.scheduler")
    if scheduler is None:
        return None
    try:
        running = scheduler.get_running_job_ids()
    except Exception:
        return IdleDrainHold.UNREADABLE
    return IdleDrainHold.CRON_JOB if running else None


def native_pending_count(owner: Any) -> int:
    if owner is None:
        return 0
    try:
        return owner.pending_count()
    except Exception:
        return 1  # Unreadable ownership cannot prove idle.


def _queued_turn_hold() -> IdleDrainHold | None:
    """A send-queue entry (queued or running) whose origin names a row of :data:`_QUEUED_TURN_HOLDS` holds the
    drain: the queued-send runner runs it outside every turn table (``running_work`` kinds ``scheduled_turn``,
    ``messaging_turn``). Read in table order; the first origin with an entry answers."""
    for origin_key, hold in _QUEUED_TURN_HOLDS.items():
        try:
            waiting = send_queue.entries_from(origin_key)
        except OSError:
            return IdleDrainHold.UNREADABLE
        if waiting:
            return hold
    return None


#: send-queue origin key -> the hold an entry carrying it is.
_QUEUED_TURN_HOLDS: dict[str, IdleDrainHold] = {
    send_queue.SCHEDULE_ORIGIN_KEY: IdleDrainHold.SCHEDULED_TURN,
    send_queue.MESSAGING_ORIGIN_KEY: IdleDrainHold.MESSAGING_TURN,
}
