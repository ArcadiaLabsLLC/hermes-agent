"""PersonaTurnExecutor with ``goal_mode=UNTIL_DONE`` — a goal set on the root, run by upstream's goal manager (B3).

Dispatcher plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §2.2, §5, §6.
The send queue is the real one on this test's isolated home; the goal engine
(``GoalManager``), the instance store and the root lookup are fakes.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import mission_chat_door
from agent_runtime.install_roots import roots
from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.work import (
    Assignment, Brief, GoalMode, RunStatus, StopReason,
)
from agent_runtime.work import RowRef
from agent_runtime.work import PersonaTurnExecutor
from agent_runtime.work import Reason, WorkRefused

from tests.agent_runtime.work_store.contract_fakes import FakeGoals

ROOT = "persona_chat_root_goal"
REF = RowRef("repo", "Repo_Brain/20 — Active Initiatives/q.md", "RT-G")
RID = "ws:repo:RT-G:2026-10-18:abc"
TEST_CMD = "scripts/run_tests.sh tests/agent_runtime/test_thing.py"


class _Instances:
    def get(self, instance_id):
        if instance_id != "inst-1":
            raise KeyError(instance_id)
        return SimpleNamespace(id="inst-1", persona_id="neko", runtime_root=str(roots.store_root()))


@pytest.fixture(autouse=True)
def no_direct_turns(monkeypatch):
    """A goal run never runs a turn itself: its turn goes through the root's send queue."""

    def refuse(args):
        raise AssertionError("a goal turn ran through the door directly instead of the send queue")

    monkeypatch.setattr(mission_chat_door, "run_mission_chat_turn", refuse)


def _assignment(request_id=RID, **kw):
    brief = Brief(title="make it work", objective="Make the thing work.", acceptance="the test is green",
                  tests=(TEST_CMD,))
    return Assignment((REF,), "inst-1", brief, request_id, goal_mode=GoalMode.UNTIL_DONE, **kw)


def _executor(goals=None):
    goals = goals or FakeGoals()
    told: list = []
    executor = PersonaTurnExecutor(instances=_Instances(), root_of=lambda store, **_: ROOT, wake=lambda: None,
                                   goals=goals)
    executor.on_settle(lambda run, outcome: told.append((run, outcome)))
    return executor, goals, told


def _settle(executor, cmid, reply, *, exit_code=0):
    entry = send_queue.find(ROOT, cmid)
    assert entry is not None, f"no queued send {cmid}"
    executor.settled(entry, exit_code, {"ok": exit_code == 0, "reply": reply})
    send_queue.remove(ROOT, cmid)  # what the runner does after on_settle


def test_until_done_sets_the_goal_with_gates_and_queues_the_first_turn():
    executor, goals, _ = _executor()
    run = executor.start(_assignment())
    goal = goals(ROOT)
    assert goal.state.goal == "Make the thing work." and goal.state.contract.outcome == "the test is green"
    assert goal.gates == [TEST_CMD]
    assert TEST_CMD in goal.state.contract.verification
    assert executor.status(run.run_id) is RunStatus.QUEUED


def test_goal_gates_can_be_turned_off():
    executor, goals, _ = _executor()
    executor.start(_assignment(goal_gates=False))
    assert goals(ROOT).gates == []


def test_a_second_goal_on_a_bound_root_is_executor_busy():
    executor, _, _ = _executor()
    executor.start(_assignment())
    with pytest.raises(WorkRefused) as refused:
        executor.start(_assignment(request_id="ws:repo:RT-G:2026-10-18:zzz"))
    assert refused.value.reason is Reason.EXECUTOR_BUSY


def test_stop_removes_a_queued_goal_run():
    executor, _, _ = _executor()
    run = executor.start(_assignment())
    assert executor.stop(run.run_id, StopReason.OPERATOR)["stopped"] is True
    assert send_queue.entries(ROOT) == []
