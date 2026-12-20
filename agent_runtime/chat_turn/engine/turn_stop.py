"""Stop on a running reply, ONE function for every door and every starter (``RT-STOP-REACHES-EVERY-RUNNING-REPLY-THROUGH-ONE-SEAM``).

A reply is started by many hands: the operator's send (admitted by the serve), a send that waited on its
busy chat (the queued-send runner), a schedule's fire, a Work pass, a goal's next turn, a lens episode, a
relay from another agent, an agent request's answer or a sub-agent's result coming back. Every one of them runs through the mission-chat
turn handler, and the handler registers ONE stop handle for the turn when it starts
(:func:`agent_runtime.chat_turn.engine.live_turns.turn_stop_handle`, upstream's ``InterruptScope``). Stop reaches a reply
through that handle, whoever started it, and two doors call this one function:

* the conversation's Stop (``runtime.operator.conversation.stop`` → ``operator_execution``);
* the Activity cancel of a chat-turn row (``runtime.work.cancel`` → ``running_work.cancel``).

Every step below applies to every turn; none asks who started it:

1. the run the turn is a pass of is told to stop (``goal_turns.stop_from_conversation``; a turn that is
   no pass of a run answers None and nothing is marked) — Stop on a pass of an until-done run ends the run;
2. a reply still waiting in its conversation's send queue is told to stop when it starts: its stop handle
   is cancelled as it registers, and upstream's scope interrupts the agent the moment it joins, so the reply
   settles ``stopped`` through its own path (the settle, the queue entry, the Work engine's ``settled``);
3. a running reply is stopped through its stop handle (and its agent's own interrupt).

The answer is one vocabulary, :class:`TurnStop`, which each door spells in its own envelope.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__layer__ = "lanes"

__all__ = [
    "ENDS_AFTER_PASS", "ENDS_NOW", "TurnStop", "helper_ended_by_its_delegation", "keep_cleared_interrupt_reason",
    "stop_turn", "stopped_by_the_person",
]

#: The reply ends now: it was interrupted here, or will be the moment it begins.
ENDS_NOW = "now"
#: A Work pass running where this process cannot reach it: it ends the run when it settles.
ENDS_AFTER_PASS = "after_pass"


@dataclass(frozen=True)
class TurnStop:
    """What one Stop reached. ``owner_observed``: a running reply here was told to stop, or a waiting one
    will be when it starts — the stop is not only recorded."""

    turn_id: str
    owner_observed: bool
    ends: str
    #: ``work_run`` when the turn was a pass of an until-done run (the whole run stops), else ``turn``.
    stopped: str = "turn"
    work_request: str = ""
    dependent_dispatches: list[dict] = field(default_factory=list)

    def block(self) -> dict:
        """The fields both doors carry, spelled once."""

        return {"outcome": "stop_requested", "stop_requested": True, "owner_observed": self.owner_observed,
                "ends": self.ends, "stopped": self.stopped,
                **({"work_request": self.work_request} if self.work_request else {}),
                "dependent_dispatches": list(self.dependent_dispatches)}


def stop_turn(session_id: str, turn_id: str, *, reason: str, scope_checked: bool = False) -> TurnStop | None:
    """Stop the reply ``turn_id`` of conversation ``session_id``; None when it names no reply of it here.

    ``turn_id`` is the client message id or its turn-id spelling (``safe_assignment_token``: the
    running-work row's ``chat_turn:<turn id>``). ``scope_checked``: the caller proved the turn belongs to
    this conversation already (an admitted send's receipt, ``operator_execution_reservation``), so a reply
    whose handle has not learnt its conversation yet is reached too.
    """

    from agent_runtime.chat_turn.engine.live_turns import stop_live_turn, stop_when_started
    from agent_runtime.chat_turn.engine.mission_chat_turns.states import TERMINAL_TURN_STATES
    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.work import stop_from_conversation

    session, named = str(session_id or ""), str(turn_id or "").strip()
    if not session or not safe_assignment_token(named):
        return None
    record = _journal(session, named)
    cmid = str((record or {}).get("client_message_id") or named)
    live_id = str((record or {}).get("turn_id") or safe_assignment_token(named))
    run = stop_from_conversation(session, cmid)
    reached = stop_live_turn(live_id, session_id=session, reason=reason, any_session=scope_checked)
    waiting = False
    if not reached and _waiting(session, live_id):
        waiting = stop_when_started(live_id, session_id=session)
        # It started between the two reads: its handle is there now, so it is stopped as a running reply.
        reached = not waiting and stop_live_turn(live_id, session_id=session, reason=reason, any_session=scope_checked)
    if run is None and not waiting and not reached:
        return None
    bound, pass_running = run if run is not None else (None, False)
    # A pass still running that this process could not reach (its record says so) ends the run at its settle.
    unsettled = record is not None and record.get("state") not in TERMINAL_TURN_STATES
    ends = ENDS_AFTER_PASS if bound is not None and (pass_running or unsettled) and not (reached or waiting) \
        else ENDS_NOW
    return TurnStop(turn_id=named, owner_observed=bool(reached or waiting), ends=ends,
                    stopped="work_run" if bound is not None else "turn",
                    work_request=bound.request_id if bound is not None else "",
                    dependent_dispatches=_cancel_dispatches(session, live_id, reason))


def _journal(session: str, named: str) -> dict | None:
    """The turn's journal record, named by its client message id or by its turn id (the running-work row's
    spelling); None when this conversation has none. It joins the two names: the run's pass is known by the
    first, the live registry by the second."""

    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record, mission_chat_turn_records
    from agent_runtime.vocabulary import safe_assignment_token

    record = mission_chat_turn_record(session_id=session, client_message_id=named)
    if record is not None:
        return record
    token = safe_assignment_token(named)
    return next((row for row in mission_chat_turn_records(session_id=session) if row.get("turn_id") == token), None)


def _waiting(session: str, live_id: str) -> bool:
    """A reply of this conversation waits in its send queue, not yet begun (either spelling of its id)."""

    import agent_runtime.chat_turn.engine.chat_root_send_queue as send_queue
    from agent_runtime.vocabulary import safe_assignment_token

    return any(entry.state != send_queue.STATE_RUNNING and safe_assignment_token(entry.client_message_id) == live_id
               for entry in send_queue.entries(session))


def _cancel_dispatches(session: str, live_id: str, reason: str) -> list[dict]:
    return cancel_turn_dispatches(session, live_id, reason=reason)


def cancel_turn_dispatches(session_id: str, turn_id: str, *,
                           reason: str = "operator_stop") -> list[dict]:
    """Cancel every ``running`` dispatch the turn ``(session_id, turn_id)`` made.

    Routed through ``running_work.cancel_work`` so a dispatch is stopped by the
    same identity-guarded seam the operator's cancel button uses, and each row
    answers for itself: ``stopping`` (a child is being killed; the supervisor
    settles it), ``cancelled`` (never started), ``already_finished`` (its result
    is kept) or a typed refusal when this process does not supervise it.
    """

    from agent_runtime.running_work import running_dispatches_owned_by_turn
    from agent_runtime.running_work import cancel_work
    from agent_runtime.running_work import KIND_DISPATCH

    answers = []
    for row in running_dispatches_owned_by_turn(session_id, turn_id):
        dispatch_id = str(row.get("dispatch_id") or "")
        verdict = cancel_work(f"{KIND_DISPATCH}:{dispatch_id}", reason=reason)
        answers.append({
            "dispatch_id": dispatch_id,
            "target_persona": row.get("target_persona") or "",
            "outcome": verdict.get("outcome") or verdict.get("code") or "unknown",
        })
    return answers


# ── how a stopped turn closes its transcript (upstream's failed-turn closer,
# ``agent/conversation_loop.py::_close_durable_failed_turn``, asks these two) ──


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
