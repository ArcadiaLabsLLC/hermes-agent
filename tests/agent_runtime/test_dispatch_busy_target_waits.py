"""RT-A-LEADS-STOP-TO-A-BUSY-HELPER-COMES-BACK-AS-WORK-FAILED.

Seen live 2026-11-19: a lead sent its lane a stop order with ``agent_chat_send(wait=false)`` while the lane was
still on the lead's first dispatch. The stop's turn was refused ``chat_busy`` before anything ran, and the
lead's chat read "Launcher Dev Agent's work failed: persona chat root is busy: ...".

Now a request is an ordinary entry on the target's real chat root in the send queue (row
``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``): the queued-send runner does not start
a root's head while that root is busy, so the request WAITS in the queue and runs once the target is free;
nothing is refused, so nothing comes back as a failure. Pinned through the real runner
(``dispatch_turn_stub.run_queue``) with only the mission-chat door stubbed.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
from tests.agent_runtime.dispatch_turn_stub import (
    StubTurn,
    bind_stub_turn,
    replies_on,
    request_policy,
    requests_in_flight,
    run_queue,
    the_sender_is,
)
from tools.agent_chat_tool import agent_chat_send

SENDER_ROOT = "persona_chat_personainst_neko_aaaaaaaaaaaa"


@pytest.fixture
def lane(tmp_path, monkeypatch):
    home = tmp_path / "bg-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    mint_placed_instance("dev")
    the_sender_is(monkeypatch, SENDER_ROOT, ("neko_supervisor", "personainst_neko"))


def _stop_order(**extra) -> dict:
    return json.loads(agent_chat_send(target="dev", message="STOP order: commit what you have and stop.",
                                      requested_by_session=SENDER_ROOT, **extra))


def test_a_message_to_a_busy_teammate_waits_and_runs_once_they_are_free(lane, monkeypatch):
    # MUTATION: have ``QueuedSendRunner.dispatch_once`` ignore ``root_is_idle`` (``idle = entry is not None``) and
    # this reddens (the request runs into the busy target).
    stub = bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "stopped at abc123", "session_id": "s-dev"}))
    result = _stop_order()
    busy = request_policy(idle=lambda root: False)

    run_queue(busy, passes=2)

    # Waiting is not failing: it runs nothing, tells nobody, and keeps its place in the target's queue.
    assert stub.calls == []
    assert replies_on(SENDER_ROOT) == []
    assert local.summarize_for_caller(local.find_request(result["dispatch_id"]))["state"] == "queued"

    run_queue(request_policy(idle=lambda root: root == result["session_id"]))

    assert len(stub.calls) == 1
    assert requests_in_flight() == []
    (reply,) = replies_on(SENDER_ROOT)
    assert "stopped at abc123" in reply.args["message"] and "Status: completed" in reply.args["message"]
    assert "persona chat root is busy" not in reply.args["message"]


def test_a_request_queues_behind_the_targets_running_turn_and_runs_after_it(lane, monkeypatch):
    """The target is mid-turn on an earlier request (running): a second request to the same thread is behind it
    in the root's order and runs only once that turn has settled."""

    from agent_runtime.chat_turn import mission_chat_door, with_turn_request
    from tests.agent_runtime.dispatch_turn_stub import run_queue_in_background

    earlier = StubTurn({"ok": True, "reply": "first done"}, block=True)
    later = StubTurn({"ok": True, "reply": "stopped at abc123", "session_id": "s-dev"})
    seen = []

    def turn(args):
        seen.append(args.message)
        return (earlier if len(seen) == 1 else later)(args)

    monkeypatch.setattr(mission_chat_door, "_turn", lambda args, request: turn(with_turn_request(args, request)))
    first = json.loads(agent_chat_send(target="dev", message="the earlier work", requested_by_session=SENDER_ROOT))
    root = first["session_id"]
    second = _stop_order(session_id=root)
    policy = request_policy(idle=lambda r: r == root)

    worker = run_queue_in_background(policy)
    assert earlier.started.wait(10)
    assert local.summarize_for_caller(local.find_request(first["dispatch_id"]))["state"] == "running"
    assert local.summarize_for_caller(local.find_request(second["dispatch_id"]))["state"] == "queued"
    assert later.calls == [], "the request ran into a busy target"
    earlier.release.set()
    worker.join(10)
    run_queue(policy)

    assert seen == ["the earlier work", "STOP order: commit what you have and stop."]
    assert requests_in_flight() == []
    assert ["stopped at abc123" in reply.args["message"] for reply in replies_on(SENDER_ROOT)] == [False, True]
