"""The operator turn's conversation, unbounded or under the wall: the call's arguments, the graceful
checkpoint and hard-wall timers (a dispatched turn's person-wait credited), the budget interrupt and the
typed wall refusal.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from threading import Event, Timer
import time
from typing import Any

import agent_runtime.chat_turn.engine.turn_budget as turn_budget
from agent_runtime.chat_turn.engine.operator_turn_runtime import _cleanup_agent_ready, _qa_silence, _run_conversation_with_usage_ledger
from agent_runtime.chat_turn.engine.run_budget import RunBudgetEnforcement, RunBudgetKind, RunBudgetTripReason
from agent_runtime.chat_turn.engine.profile_runner.errors import RunBudgetExceeded
from agent_runtime.chat_turn.engine.profile_runner.model_input_observability import _attach_model_input_observability
from agent_runtime.chat_turn.engine.profile_runner.status import _emit_request_timing

if TYPE_CHECKING:
    from agent_runtime.chat_turn.engine.operator_turn_policy import OperatorTurn

__layer__ = "lanes"

__all__ = ["conversation_kwargs", "converse_unbounded", "converse_under_wall", "start_wall_timers", "wall_timer_fired", "interrupt_for_budget", "wall_exceeded"]


def conversation_kwargs(turn: OperatorTurn) -> dict[str, Any]:
    request = turn.request
    conversation_kwargs: dict[str, Any] = {
        "user_message": request.user_message,
        "system_message": request.system_message,
        "task_id": request.task_id,
    }
    if request.conversation_history is not None:
        conversation_kwargs["conversation_history"] = request.conversation_history
    if request.reuse_current_user_message:
        conversation_kwargs["reuse_current_user_message"] = True
    if request.user_image_paths and isinstance(request.user_message, str):
        from agent_runtime.chat_turn.engine.operator_images import native_user_message

        conversation_kwargs["user_message"], conversation_kwargs["persist_user_message"] = native_user_message(
            request.user_message, request.user_image_paths)
    if request.stream_callback is not None:
        stream_callback, echo = request.stream_callback, turn.reply_echo

        def hear(delta: str | None) -> None:
            # The turn's reply echo hears each delta before the caller does (``thinking_echo``).
            echo.said(delta)
            stream_callback(delta)

        conversation_kwargs["stream_callback"] = hear
    return conversation_kwargs


def converse_unbounded(turn: OperatorTurn, agent_ready_cleanup: Any) -> tuple[Any, Any, dict[str, Any]]:
    request, agent, timing = turn.request, turn.agent, turn.timing
    try:
        _qa_silence(request, None)
        conversation_started = time.perf_counter()
        raw_result = _run_conversation_with_usage_ledger(agent, conversation_kwargs(turn))
        _attach_model_input_observability(raw_result, agent=agent, request=request)
        timing["conversation_call_ms"] = _emit_request_timing(request, "conversation_call", conversation_started)
        timing["run_budget"] = turn.ledger.accounting()
        return raw_result, agent, timing
    finally:
        _cleanup_agent_ready(agent_ready_cleanup, request)


def converse_under_wall(turn: OperatorTurn, max_wall_seconds: float, agent_ready_cleanup: Any
) -> tuple[Any, Any, dict[str, Any]]:
    request, agent, timing = turn.request, turn.agent, turn.timing
    wall_checkpoint = turn.wall_checkpoint
    expired = Event()
    wall_checkpoint.bind(agent)
    timers = start_wall_timers(turn, max_wall_seconds, expired)
    try:
        _qa_silence(request, expired)
        conversation_started = time.perf_counter()
        raw_result = _run_conversation_with_usage_ledger(agent, conversation_kwargs(turn))
        _attach_model_input_observability(raw_result, agent=agent, request=request)
        timing["conversation_call_ms"] = _emit_request_timing(request, "conversation_call", conversation_started)
    except BaseException:
        timing["conversation_call_ms"] = _emit_request_timing(request, "conversation_call", conversation_started, status="failed")
        if expired.is_set():
            raise wall_exceeded(turn, max_wall_seconds)
        raise
    finally:
        turn._wall_closed = True  # a re-armed wall (``wall_timer_fired``) arms nothing after this
        for timer in list(timers):
            timer.cancel()
        _cleanup_agent_ready(agent_ready_cleanup, request)
    if expired.is_set():
        raise wall_exceeded(turn, max_wall_seconds)
    # The checkpoint fired and the turn still landed a reply: hand the
    # caller the typed provenance so it settles the turn as a
    # budget-ended turn instead of a plain completion.
    if wall_checkpoint.engaged and isinstance(raw_result, dict):
        raw_result["wall_budget_checkpoint"] = wall_checkpoint.summary()
    timing["run_budget"] = turn.ledger.accounting()
    return raw_result, agent, timing


def start_wall_timers(turn: OperatorTurn, max_wall_seconds: float, expired: Event) -> list[Timer]:
    """Arm the graceful checkpoint (when the budget supports one) and the hard wall."""

    wall_checkpoint = turn.wall_checkpoint
    timers: list[Timer] = []
    # The graceful checkpoint opens BEFORE the hard wall (by the
    # reserved window). The hard wall below stays armed at the real
    # deadline as the last resort — it is no longer the first thing that
    # happens when a turn runs long.
    if wall_checkpoint.budget.supports_checkpoint:
        checkpoint_timer = Timer(
            wall_checkpoint.budget.seconds_until_checkpoint(),
            lambda: wall_checkpoint.engage(
                trigger=turn_budget.CHECKPOINT_TRIGGER_TIMER
            ),
        )
        checkpoint_timer.daemon = True
        checkpoint_timer.start()
        timers.append(checkpoint_timer)
    timer = Timer(max_wall_seconds, lambda: wall_timer_fired(turn, max_wall_seconds, expired, timers, 0.0))
    timer.daemon = True
    timer.start()
    timers.append(timer)
    return timers


def wall_timer_fired(turn: OperatorTurn, max_wall_seconds: float, expired: Event, timers: list[Timer], credited: float) -> None:
    """The hard wall, less a dispatched turn's person-wait: an agent request's target waiting on its lead's person
    (an approval card with no expiry) is not over budget for it (row
    ``RT-FU-A-DISPATCHED-HELPERS-APPROVAL-EXPIRES-UNSEEN-IN-60-SECONDS``). The timer re-arms for the
    wait not yet credited; any other turn's wait reads 0 and the wall fires as before."""

    from agent_runtime.session_controls import dispatched_person_wait_seconds

    if turn._wall_closed:
        return
    waited = dispatched_person_wait_seconds(turn.request.client_message_id)
    # MUTATION: fire the wall here regardless of ``waited`` and
    # test_the_turns_hard_wall_waits_out_a_person_wait reddens.
    if waited > credited + 0.05 and not expired.is_set():
        timer = Timer(waited - credited,
                      lambda: wall_timer_fired(turn, max_wall_seconds, expired, timers, waited))
        timer.daemon = True
        timers.append(timer)
        timer.start()
        return
    interrupt_for_budget(turn, max_wall_seconds, expired)


def interrupt_for_budget(turn: OperatorTurn, max_wall_seconds: float, expired: Event) -> None:
    expired.set()
    # Recorded where the bound actually FIRED (the timer thread), so
    # the accounting is already true by the time the main thread
    # raises. An ESCALATION: if the graceful checkpoint had already
    # opened, this replaces the `lands_turn` row with the hard kill
    # that followed it — both happened, and the kill is the fact.
    turn.ledger.trip(
        RunBudgetKind.WALL,
        RunBudgetTripReason.WALL_CLOCK_EXCEEDED,
        consumed=turn.wall_checkpoint.consumed_seconds(),
        detail=f"wall_seconds={max_wall_seconds:g}",
        enforcement=RunBudgetEnforcement.TRIPS_RUN,
    )
    agent = turn.agent
    if hasattr(agent, "interrupt"):
        try:
            agent.interrupt("live run budget exceeded")
        except Exception:
            pass
    if turn.request.progress_callback is not None:
        turn.request.progress_callback(
            {
                "type": "run.progress",
                "phase": "runaway_warning",
                "severity": "critical",
                "step": "wall_clock_budget_exceeded",
                "status": "failed",
                "summary": f"Live run exceeded wall-clock budget: wall_seconds={max_wall_seconds:g}",
            }
        )


def wall_exceeded(turn: OperatorTurn, max_wall_seconds: float) -> RunBudgetExceeded:
    return RunBudgetExceeded(
        f"live run budget exceeded: wall_seconds={max_wall_seconds:g}",
        session_id=getattr(turn.agent, "session_id", None),
        wall_budget=turn.wall_checkpoint.summary(),
        run_budget=turn.ledger.accounting(),
    )

