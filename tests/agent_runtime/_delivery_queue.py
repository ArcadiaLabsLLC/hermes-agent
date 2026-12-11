"""Drive a finished dispatch's delivery the way production does: through the chat send queue.

``record_completion`` queues the send; ``run_deliveries`` runs the queue's runner once per pass with
only the turn stubbed (``run_turn``), and ``origin_of`` reads the delivery marker off a turn's args.
"""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime import chat_root_send_runner
from agent_runtime.chat_root_send_queue import DISPATCH_ORIGIN_KEY
from agent_runtime.chat_root_send_runner import RunnerPolicy
from agent_runtime.dispatch_delivery import DispatchDeliveryLane, DrainPolicy, parse_delivery_requested_by
from tests._downstream._seams import run_queued_sends_once


class Turns:
    """A ``run_turn`` stub: records each turn's args and answers ``answer`` (an Exception is raised)."""

    def __init__(self, answer=(0, {"ok": True})):
        self.args: list[SimpleNamespace] = []
        self.answer = answer

    def __call__(self, args):
        self.args.append(args)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def run_deliveries(monkeypatch, run_turn, *, sender_persona, idle=True, passes=1, no_turn_in_flight=lambda root: True):
    """Run the send queue *passes* times with the dispatch lane installed; the chat is idle unless told."""

    if monkeypatch is None:  # a child interpreter's script: no pytest fixture to undo it
        chat_root_send_runner.LANE_RETRY_SECONDS = 0.0
    else:
        monkeypatch.setattr(chat_root_send_runner, "LANE_RETRY_SECONDS", 0.0)
    policy = RunnerPolicy(
        root_is_idle=lambda root: idle, run_turn=run_turn, no_turn_in_flight=no_turn_in_flight,
        lanes={DISPATCH_ORIGIN_KEY: DispatchDeliveryLane(DrainPolicy(sender_persona=sender_persona))},
    )
    for _ in range(passes):
        run_queued_sends_once(policy)


def origin_of(args):
    """The typed delivery marker (dispatch id, notify flag, outcome state, target thread) a turn carries."""

    return parse_delivery_requested_by(args.requested_by)


def delivered(monkeypatch, sender_persona, *, answer=(0, {"ok": True})) -> list[dict]:
    """One queue pass; the deliveries it ran, as ``{dispatch_id, root_session_id, message}``."""

    turns = Turns(answer)
    run_deliveries(monkeypatch, turns, sender_persona=sender_persona)
    return [{"dispatch_id": origin_of(turn).dispatch_id, "root_session_id": turn.session_id, "message": turn.message}
            for turn in turns.args]
