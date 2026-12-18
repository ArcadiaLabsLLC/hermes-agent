"""A QA run can leave a discussion turn unresolved across a serve death, so the recovery offers are readable live.

Row RT-FU-A-QA-RUN-CAN-HOLD-A-DISCUSSION-TURN-BEFORE-IT-STARTS-SO-A-SERVE-DEATH-LEAVES-IT-UNRESOLVED. The serve
death is the first service stopping its room driver with its worker still held; a second service on the same
files then adopts the room, as the next serve does.
"""
from __future__ import annotations

import pytest

from tests.agent_runtime.discussion_principal import call as discussion_call
from agent_runtime.chat_turn.engine import qa_turn_overrides
from agent_runtime.discussions import DiscussionService, rpc
from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
from tests.agent_runtime.test_discussion_definition_store import write_definition
from tests.agent_runtime.test_discussion_definitions import table_value
from tests.agent_runtime.test_discussion_runtime import ExecutionContext, room_timings, wait_until

pytestmark = pytest.mark.timeout(180)

def _offers(service, run_id):
    view = discussion_call(service, "run.get", {"workspace_id": "ws", "run_id": run_id, "client_scope": "a"*64}, actor_id="console")
    return [(offer["operation"], offer["label"]) for task in view["tasks"] for offer in task["recovery_actions"]]


@pytest.mark.parametrize("qa", (True, False), ids=("qa-namespace", "owner-namespace"))
def test_a_held_turn_whose_serve_dies_offers_retry_and_leave_unresolved(tmp_path, monkeypatch, qa):
    """Killing mutations: drop the hold loop in ``NativeTurns._execute`` (the QA case's turn settles, no offers);
    drop the admission check in ``_qa_hold_seconds`` (the owner case holds and never settles)."""
    # A real stagec-* namespace would move every store root under it, so the QA case stands in the gate's answer;
    # the owner case runs the real gate on this process's (non-QA) environment.
    if qa:
        monkeypatch.setattr(qa_turn_overrides, "qa_turn_overrides_admitted", lambda env=None: True)
    else:
        assert not qa_turn_overrides.qa_turn_overrides_admitted()
    timings = room_timings(lease_ttl=5.0)
    context = ExecutionContext(tmp_path)
    first = DiscussionService(context, feed=DISCUSSION_SUBSCRIPTIONS, **timings)
    second = None
    try:
        first.start()
        saved = write_definition(first.definitions, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value(2))
        run = first.begin("ws", "table", expect_revision=saved.revision, key="start",
                          topic="Review the design [[qa:hold_before_turn 120]]", actor_id="operator", client_scope="a"*64)
        run_id = run["run_id"]
        if not qa:
            wait_until(lambda: [r for r in first.attempts.rows(run_id)
                                if r["stage"] == "terminal" and r["receipt"]["status"] == "settled"])
            assert context.calls and _offers(first, run_id) == []
            return
        wait_until(lambda: [r for r in first.attempts.rows(run_id) if r["stage"] == "running"])
        assert context.calls == []  # held before the native turn: no journal record exists
        assert first.runtime.stop(timeout=10.0)
        second = DiscussionService(ExecutionContext(tmp_path), feed=DISCUSSION_SUBSCRIPTIONS, **timings)
        second.start()
        wait_until(lambda: _offers(second, run_id))
        assert _offers(second, run_id) == [("retry", "Retry task"), ("abandon", "Leave unresolved")]
    finally:
        if second is not None:
            second.close()
        first.close()
        first.turns._pool.shutdown(wait=True)  # the held worker leaves on the close's Stop
