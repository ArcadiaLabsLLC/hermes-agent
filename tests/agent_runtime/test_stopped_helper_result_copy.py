"""``RT-STOPPED-HELPER-RESULT-SAYS-NOT-PROCESSED``: a stopped helper's result does not say "not processed".

Seen live 2026-11-12 (Eternia lane w1112b-turn5, hermes b2d9d99738, picture 08): a helper stopped from the
Activity list handed its result back to the parent chat as "Partial output: Your request was not
processed. Send it again if you still want me to carry it out."

Reproduced whole: a turn of the session owner whose model calls ``delegate_task``, the helper's own model call held
(``held``), ``runtime.work.cancel`` on the helper's running-now row (the Activity list's
"Cancel it"), and the delegation's own completion delivery forging the result turn — the text asserted on is what the
parent's model was sent. The sentence is the core's failed-turn boundary: the stopped child's closer wrote
it into the CHILD's transcript (its interrupt reason is "parent delegation ended", not a person's stop),
and the delegation result takes the child's last assistant text as its partial output. A helper has no
person to send anything again; its tail is now closed with the hidden interrupt row, as a stopped reply's
is, so the result quotes only what the helper really wrote.

Killing mutations (reds recorded in the commit body):
* ``_close_durable_failed_turn`` drops ``or helper_ended_by_its_delegation(agent, result)`` → the
  nothing-written case red (the sentence is back; a helper that had written half a reply has a closed tail
  and never got the boundary — that case pins that its own words are what the result quotes);
* ``turn_stop.helper_ended_by_its_delegation`` drops its ``_delegate_depth`` check, or answers for any recorded
  reason → the control red.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import helper_ended_by_its_delegation as _helper_ended_by_its_delegation
from agent.interrupt_control import HELPER_DELEGATION_ENDED_REASON
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.test_owner_running_calls import CANCEL, chat, desk, persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_stopped_reply_stored_marker import held  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(240)  # a real gateway start and its turns
ASK = "Please delegate the star count."
NOT_PROCESSED = "Your request was not processed"


def test_a_stopped_helpers_result_quotes_only_what_the_helper_wrote(desk, held):  # noqa: F811
    from agent.subagents import background as async_delegation

    def told(goal) -> str | None:
        return next((str(body["messages"][-1]["content"]) for body in desk.model.requests
                     if "ASYNC DELEGATION" in str(body["messages"][-1].get("content"))
                     and goal in str(body["messages"][-1]["content"])), None)

    held.when = lambda body: "HELPER-GOAL" in str(next(m["content"] for m in body["messages"] if m["role"] == "user"))
    try:
        for partial in ("", "Twelve stars so far"):
            goal = f"HELPER-GOAL: count the stars. {partial}".strip()
            held.partial = partial
            held.entered.clear()
            desk.model.script = [{"tool": "delegate_task", "args": {"goal": goal, "context": "x", "background": True}},
                                 {"text": "Dispatched."}, {"text": "Noted the result."}]
            assert desk.authority.turn(ASK, session_id=desk.chat["session_id"]).outcome == "completed"
            assert held.entered.wait(60), "the helper never reached the model"
            [running] = [key for key, record in async_delegation._records.items() if record.get("status") == "running"]
            cancel = desk.ask(CANCEL, work_id=f"delegation:{running}")
            assert cancel["result"]["interrupted"] == 1, cancel

            result = wait_for(lambda: told(goal), 60, what="the stopped helper's result")  # noqa: B023
            assert "status=interrupted" in result, result
            assert NOT_PROCESSED not in result, f"the helper's result carries the failed-turn sentence:\n{result}"
            if partial:
                assert f"Partial output:\n{partial}" in result, f"the helper's own words were not kept:\n{result}"
    finally:
        # A finished delegation stays in the process-global registry, which a later bundle member's running-work
        # projection reads as ``live`` (FH-THREE-ENGINE-TESTS-RED-ONLY-INSIDE-A-BUNDLE).
        async_delegation._reset_for_tests()


def test_only_a_helper_ended_by_its_delegation_is_spared_the_notice():
    """Controls: an agent a person talks to keeps the notice for this reason, and a helper keeps it for any other."""

    def ended(depth: int, reason: str | None, **result) -> bool:
        agent = SimpleNamespace(_delegate_depth=depth, _turn_cleared_interrupt_reason=reason)
        return _helper_ended_by_its_delegation(agent, {"interrupted": True, **result})

    assert ended(1, HELPER_DELEGATION_ENDED_REASON) is True
    assert ended(0, HELPER_DELEGATION_ENDED_REASON) is False, "a top-level turn is not a helper"
    assert ended(1, "gateway shutdown") is False and ended(1, None) is False, "another interrupt keeps the notice"
    assert ended(1, HELPER_DELEGATION_ENDED_REASON, failed=True) is False
    assert ended(1, HELPER_DELEGATION_ENDED_REASON, interrupted=False) is False


def test_the_reason_is_the_one_a_delegation_stops_its_child_with():
    import inspect

    from agent.subagents.child_run import _signal_child_stop

    assert inspect.signature(_signal_child_stop).parameters["tool_reason"].default == HELPER_DELEGATION_ENDED_REASON
