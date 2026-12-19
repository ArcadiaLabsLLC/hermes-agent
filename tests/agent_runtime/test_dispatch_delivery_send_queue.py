"""A finished dispatch reaches its sender's chat through the chat send queue, like every queued send.

Row ``RT-PKG-A-FINISHED-DISPATCH-DELIVERS-THROUGH-THE-CHAT-SEND-QUEUE``: ``record_completion`` queues
the delivery send (``dispatch_store.queue_delivery``); the queue's runner starts it when the chat is
idle and hands it to ``DispatchDeliveryLane``, which forges the block and settles the dispatch row.
Per chat, deliveries run in the queue's arrival order (its ``seq``). Only the turn is stubbed.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.running_work import dispatch_store
from agent_runtime.chat_turn import chat_root_send_runner
from agent_runtime.chat_turn import RunnerPolicy
from agent_runtime.running_work import DispatchDeliveryLane, DrainPolicy, terminal_forge_rejections
from hermes_cli.harness_parts.persona.chat_tickets_commands import _cmd_mission_chat_dispatch_redeliver
from tests._downstream._seams import run_queued_sends_once

ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"
OWNER = ("neko_supervisor", "personainst_neko_agent_1")


@pytest.fixture(autouse=True)
def store_home(tmp_path, monkeypatch, isolate_agent_runtime_root):
    home = tmp_path / "bg-home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    monkeypatch.setattr(chat_root_send_runner, "LANE_RETRY_SECONDS", 0.0)
    return home


class _Chat:
    """The sender's chat: whether it is idle, and the turns run on it."""

    def __init__(self, answer=(0, {"ok": True})):
        self.idle = True
        self.turns: list[SimpleNamespace] = []
        self.answer = answer

    def run_turn(self, args, request):
        self.turns.append(args)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def policy(self, *, in_flight=lambda root: True) -> RunnerPolicy:
        lane = DispatchDeliveryLane(DrainPolicy(sender_persona=lambda root: OWNER if root == ROOT else None))
        return RunnerPolicy(root_is_idle=lambda root: self.idle, run_turn=self.run_turn,
                            lanes={send_queue.DISPATCH_ORIGIN_KEY: lane}, no_turn_in_flight=in_flight)


def _finished(reply: str = "3 failures") -> str:
    dispatch_id = dispatch_store.mint_dispatch_id()
    dispatch_store.record_dispatch(dispatch_id=dispatch_id, sender_session_id=ROOT, target_persona="dev",
                                   target_instance_id="", title="Run the suite", ask="Run it.",
                                   notify_operator=False)
    dispatch_store.record_completion(dispatch_id, state=dispatch_store.STATE_COMPLETED, reply=reply,
                                     target_session_id="persona_chat_personainst_dev_bbbbbbbbbbbb")
    return dispatch_id


def _delivery(dispatch_id: str) -> str:
    return str(dispatch_store.get_dispatch(dispatch_id)["delivery_state"])


def test_a_finished_dispatch_to_a_busy_chat_is_delivered_once_it_goes_idle():
    """KILLING MUTATION (seen red): ``record_completion`` not calling ``queue_delivery`` -> no turn ever runs."""

    chat = _Chat()
    chat.idle = False
    dispatch_id = _finished()
    run_queued_sends_once(chat.policy())
    assert chat.turns == [] and _delivery(dispatch_id) == dispatch_store.DELIVERY_PENDING

    chat.idle = True
    run_queued_sends_once(chat.policy())
    run_queued_sends_once(chat.policy())
    assert [turn.client_message_id for turn in chat.turns] == [dispatch_store.delivery_client_message_id(dispatch_id)]
    assert "3 failures" in chat.turns[0].message and chat.turns[0].session_id == ROOT
    assert _delivery(dispatch_id) == dispatch_store.DELIVERY_DELIVERED
    assert not send_queue.has_entries(ROOT)


def test_a_poisoned_delivery_stops_at_the_cap_with_a_drop_reason():
    """KILLING MUTATION (seen red): ``begin_delivery_attempt`` without its cap -> a ninth turn runs, never dropped."""

    chat = _Chat(answer=RuntimeError("the turn takes the serve down"))
    dispatch_id = _finished()
    for _ in range(dispatch_store.MAX_DELIVERY_ATTEMPTS + 3):
        run_queued_sends_once(chat.policy())
    row = dispatch_store.get_dispatch(dispatch_id)
    assert len(chat.turns) == dispatch_store.MAX_DELIVERY_ATTEMPTS
    assert row["delivery_state"] == dispatch_store.DELIVERY_DROPPED
    assert row["delivery_error"] == dispatch_store.DROP_REASON_ATTEMPT_CAP
    assert not send_queue.has_entries(ROOT)


def test_redeliver_re_queues_a_dropped_delivery(capsys):
    """KILLING MUTATION (seen red): ``rearm_delivery`` not calling ``queue_delivery`` -> the re-armed row never runs."""

    refusal = sorted(terminal_forge_rejections())[0]
    chat = _Chat(answer=(2, {"ok": False, "error_kind": refusal}))
    dispatch_id = _finished()
    run_queued_sends_once(chat.policy())
    assert _delivery(dispatch_id) == dispatch_store.DELIVERY_DROPPED
    assert not send_queue.has_entries(ROOT)

    assert _cmd_mission_chat_dispatch_redeliver(SimpleNamespace(dispatch_id=dispatch_id, json=True)) == 0
    capsys.readouterr()
    chat.answer = (0, {"ok": True})
    run_queued_sends_once(chat.policy())
    assert len(chat.turns) == 2 and _delivery(dispatch_id) == dispatch_store.DELIVERY_DELIVERED


def test_a_dead_turn_with_a_free_lease_is_not_stacked_on(monkeypatch):
    """KILLING MUTATION (seen red): the runner's ready check without the journal half -> the delivery runs."""

    in_flight = [{"client_message_id": "cm-dead", "state": "executing"}]
    monkeypatch.setattr(chat_root_send_runner, "mission_chat_turn_records", lambda session_id: in_flight)
    chat = _Chat()
    dispatch_id = _finished()
    run_queued_sends_once(chat.policy(in_flight=chat_root_send_runner._no_turn_in_flight))
    assert chat.turns == [] and _delivery(dispatch_id) == dispatch_store.DELIVERY_PENDING

    in_flight.clear()
    run_queued_sends_once(chat.policy(in_flight=chat_root_send_runner._no_turn_in_flight))
    assert _delivery(dispatch_id) == dispatch_store.DELIVERY_DELIVERED


def test_deliveries_to_one_chat_run_in_the_order_they_were_queued():
    """KILLING MUTATION (seen red): ``chat_root_send_queue._entries_in`` sorting by ``-seq`` -> the later runs first."""

    chat = _Chat()
    first, second = _finished("first"), _finished("second")
    run_queued_sends_once(chat.policy())
    run_queued_sends_once(chat.policy())
    assert [turn.client_message_id for turn in chat.turns] == [
        dispatch_store.delivery_client_message_id(first), dispatch_store.delivery_client_message_id(second)]


def test_the_drain_thread_still_delivers_background_completions_and_keeps_async_sends_accepted(monkeypatch):
    """KILLING MUTATION (seen red): the drain loop without its ``drain_background_completions`` pass -> no pass runs."""

    import threading

    from agent_runtime.running_work import delivery_drain_is_live, drain, start_delivery_drain

    passed = threading.Event()
    monkeypatch.setattr(drain, "drain_background_completions", lambda policy=None: passed.set())
    stop = threading.Event()
    thread = start_delivery_drain(stop_event=stop, interval_seconds=0.01)
    try:
        assert passed.wait(10)
        # chat_admission's ``wait=false`` promise keys on this liveness.
        assert delivery_drain_is_live()
    finally:
        stop.set()
        thread.join(10)
