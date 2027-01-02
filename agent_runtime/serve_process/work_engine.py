"""What a serve starts beside its request lanes for Work: the Work executor with its row door, the schedule ticker and the
realm-less workspaces' shared-chat fold.
"""

from __future__ import annotations

import functools
from typing import Any

from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["start_realmless_fold_ticker", "start_serve_scheduler", "start_serve_work_engine"]


def start_serve_work_engine(session: Any) -> Any:
    """Build the serve's Work executor (work plan §6.3) and the row door its schedule fires call; nothing ticks.

    A claim starts its agent's turn on ``session.work_executor`` (the RPC context's ``work_executor`` door) and a
    schedule fire through the scheduler started here, on ``session.start_row`` (``work.fire_row`` bound to the
    executor and the boards) (RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-
    RUN-RECORDS).

    The executor starts on every install: they carry chat goals too (a direct turn's goal settle, a judge
    ``wait``'s wake on the queued-send runner's pass) and a phone keeps those. Each step over a module a bundle
    profile switches off asks ``module_presence.runs_here``. On a phone the row door is handed no board sync
    (``work.boards.serve_hooks.engine_hooks``), and the brains' remote check is not
    built (RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON). Returns
    the executor.
    """

    from agent_runtime.chat_tools import shipped
    from agent_runtime.work import engine_hooks, fire_row, home_scope
    from agent_runtime.work import PersonaTurnExecutor

    home = getattr(session, "serve_request_home", None)
    with home_scope(home):
        session.work_executor = PersonaTurnExecutor(draining=lambda: session.drain_state is not None)
        session.start_row = functools.partial(fire_row, session.work_executor, **engine_hooks())
    if shipped("agent_runtime.work.boards.sync"):
        start_serve_thread(_send_unsent, name="harness-serve-unsent-edits", args=(home,))
    start_serve_scheduler(session)
    start_serve_thread(_note_bots, name="harness-serve-bots-on", args=(home,))
    if shipped("agent_runtime.shared_chats.workspace_chat_fold"):
        # A realm-less workspace's shared chats ride no realm pull (RT-PROJECT-CHAT-FOLD-REALMLESS).
        start_realmless_fold_ticker(stop_event=session.liveness_stop, home=home)
    return session.work_executor


def _note_bots(home: Any) -> None:
    """Whether a bot is to answer; a home from before this note has one after its first start."""
    from agent_runtime.install_roots import runs_here

    # MUTATION: leave the question out and test_no_phone_ships_the_bots_part finds the part in the phone's bundle.
    if not runs_here("agent_runtime.messaging.platforms"):
        return
    from agent_runtime.messaging import note_whether_one_is_on
    from agent_runtime.work import home_scope

    with home_scope(home):
        note_whether_one_is_on()


def _send_unsent(home: Any) -> None:
    from agent_runtime.work import home_scope, send_unsent

    with home_scope(home):
        send_unsent()


def start_serve_scheduler(session: Any) -> Any:
    """Tick the serve's ``ServeTickScheduler`` (dispatcher plan §2.3, B4) on the Work executor.

    Started with the Work executor, so a fire queues through the same executor whose settles the runner
    reports; it fires nothing once the drain begins. Returns the scheduler.
    """

    from agent_runtime.work import home_scope
    from agent_runtime.work import scheduler_hooks
    from agent_runtime.work_schedules import ServeTickScheduler, start_schedule_ticker

    home = getattr(session, "serve_request_home", None)
    with home_scope(home):
        session.scheduler = ServeTickScheduler(executor=session.work_executor,
                                               start_row=getattr(session, "start_row", None),
                                               can_dispatch=lambda: session.drain_state is None,
                                               **scheduler_hooks())
    session.scheduler_thread = start_schedule_ticker(stop_event=session.liveness_stop, scheduler=session.scheduler,
                                                     home=home, on_moved=_tell_eternia)
    return session.scheduler


def _tell_eternia() -> None:
    """A schedule ran, stopped or ended: whoever shows them reads them again."""

    from agent_runtime.serve import ListKind, publish_list_change

    publish_list_change(ListKind.SCHEDULES, {})


def start_realmless_fold_ticker(*, stop_event: Any, interval_s: float | None = None, home: Any = None) -> Any:
    """Fold this namespace's realm-less shared workspaces every ``interval_s`` on a daemon thread until ``stop_event``.

    ``agent_runtime.shared_chats.workspace_chat_fold.fold_realmless_workspaces`` is the tick (bounded, round-robin); the
    cursor lives in this loop, never in a module. A failed tick is logged, never fatal; ``home`` is the
    serve's request home, bound around every tick like the schedule ticker's.
    """

    import logging

    from agent_runtime.shared_chats import REALMLESS_FOLD_TICK_S, fold_realmless_workspaces
    from agent_runtime.work import home_scope

    wait = REALMLESS_FOLD_TICK_S if interval_s is None else interval_s

    def _loop() -> None:
        cursor = 0
        while not stop_event.wait(wait):
            try:
                with home_scope(home):
                    cursor = int(fold_realmless_workspaces(cursor=cursor).get("next_cursor") or 0)
            except Exception:
                logging.getLogger(__name__).warning("realm-less workspace chat fold failed", exc_info=True)

    return start_serve_thread(_loop, name="harness-workspace-chat-fold")
