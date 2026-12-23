"""How a stopped turn closes its transcript: upstream's failed-turn closer
(``agent/conversation_loop.py::_close_durable_failed_turn``) asks whether a person, or a helper's delegation, ended it."""

from __future__ import annotations

__layer__ = "lanes"

__all__ = ["helper_ended_by_its_delegation", "keep_cleared_interrupt_reason", "stopped_by_the_person"]


def keep_cleared_interrupt_reason(agent) -> None:
    """Keep the turn's recorded interrupt reason past ``clear_interrupt`` (``agent/interrupt_control.py::
    _reset_interrupt_flags``) as ``_turn_cleared_interrupt_reason``: the failed-turn closer runs after the
    finalizer cleared the interrupt. An agent that recorded no reason keeps the one it had."""

    if reason := getattr(agent, "_tool_interrupt_reason", None):
        agent._turn_cleared_interrupt_reason = reason


def stopped_by_the_person(agent, result: dict) -> bool:
    """The person pressed Stop: the turn ended ``interrupted`` on a RECORDED reason in
    ``interrupt_control.PERSON_STOP_REASONS`` (kept by :func:`keep_cleared_interrupt_reason`). The console's
    Stop arrives as a hard stop carrying the words "Stopped by the user", so the result's
    ``interrupt_message`` is no signal. An agent that recorded no reason counts when the result names
    nothing. Every other interrupt (a restart, a watchdog, a run budget, a correction) keeps the notice."""

    from agent.interrupt_control import PERSON_STOP_REASONS

    if result.get("failed") or result.get("interrupted") is not True:
        return False
    reason = getattr(agent, "_turn_cleared_interrupt_reason", None)
    return reason in PERSON_STOP_REASONS if reason else not result.get("interrupt_message")


def helper_ended_by_its_delegation(agent, result: dict) -> bool:
    """A delegated child (``_delegate_depth`` > 0) stopped because its delegation ended — the operator
    cancelled the helper, its parent stopped, it ran out of time (``delegate_tool_child_run.
    _signal_child_stop``'s reason, kept by :func:`keep_cleared_interrupt_reason`). Nobody sent it a request
    to send again: the failed-turn notice in its transcript was quoted back to the parent as the helper's
    "Partial output" (RT-STOPPED-HELPER-RESULT-SAYS-NOT-PROCESSED)."""

    from agent.interrupt_control import HELPER_DELEGATION_ENDED_REASON

    if result.get("failed") or result.get("interrupted") is not True or not getattr(agent, "_delegate_depth", 0) > 0:
        return False
    return getattr(agent, "_turn_cleared_interrupt_reason", None) == HELPER_DELEGATION_ENDED_REASON
