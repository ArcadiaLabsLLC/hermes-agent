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
sees it (upstream's gateway drain reads the same set). The refusal
names WHICH hold answered, so the launcher reads the reason and never guesses
at idleness from a ``work`` count.

A reply runs in this program too (:func:`chats_hold`). What another Hermes runs on this folder holds nothing: it goes on
when this serve ends.
"""
from __future__ import annotations

import sys
from contextlib import nullcontext
from enum import Enum
from typing import Any

from agent_runtime.discussions import DiscussionError

__layer__ = "lanes"

__all__ = ["IdleDrainHold", "chats_hold", "claim_idle_drain", "claim_restart_drain", "idle_hold", "native_pending_count"]


class IdleDrainHold(str, Enum):
    """Why an idle-drain claim was refused — the ``held_by`` of the refusal."""

    CHAT_TURN = "chat_turn"
    LONG_RUN = "long_run"
    DISCUSSION = "discussion"
    CRON_JOB = "cron_job"
    UNREADABLE = "unreadable"

    @property
    def reason(self) -> str:
        """The refusal's ``reason`` word, unchanged for older clients."""
        return "unavailable" if self is IdleDrainHold.UNREADABLE else "busy"


def chats_hold() -> IdleDrainHold | None:
    """Whether a chat replies in this program."""

    from agent_runtime.store import owner_in_this_process, owner_work

    if (here := owner_in_this_process()) is None or here.running() is None:
        return None
    work = owner_work()
    if not work.answered:
        return IdleDrainHold.UNREADABLE
    return IdleDrainHold.CHAT_TURN if work.chats else None


def claim_restart_drain(session: Any, chats: IdleDrainHold | None = None) -> IdleDrainHold | None:
    """A person's restart is refused by a chat turn and by a long run, never by the rest of :func:`idle_hold`:
    begun, it would close every door until the generation ends. ``chats``: :func:`chats_hold`. Called under the serve
    admission lock."""
    if chats is IdleDrainHold.CHAT_TURN:
        return chats
    return IdleDrainHold.LONG_RUN if _long_run_going(session) else None


def _long_run_going(session: Any) -> bool:
    return any(getattr(item, "is_long_run", False) for item in session.inflight.values())


def idle_hold(session: Any, chats: IdleDrainHold | None = None) -> IdleDrainHold | None:
    """THE idle answer: what holds this serve busy, or ``None`` when it is idle. A read, called under the serve
    admission lock: the idle drain claims on it (:func:`claim_idle_drain`) and the liveness pump's ``busy``
    frame carries it as ``held_by`` (``serve_busy.busy_frame``), so the busy light goes out exactly when a
    restart ``--if-idle`` would be let through. Discussion ownership that cannot be read holds it as ``unreadable``."""
    if chats is not None:
        return chats
    if _long_run_going(session):
        return IdleDrainHold.LONG_RUN
    held = _cron_job_hold()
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


def claim_idle_drain(session: Any, chats: IdleDrainHold | None = None) -> IdleDrainHold | None:
    """Called under the serve admission lock: :func:`idle_hold`, then the discussion owner fences its own."""
    hold = idle_hold(session, chats)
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
