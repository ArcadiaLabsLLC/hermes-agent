"""``RT-WORK-CLAIM-RUNS-UNTIL-DONE``: a claim can ask its run to keep going until the task is done.

Owner ruling 2026-11-12: at most upstream's default goal budget of passes, 30 minutes per pass, a visible Stop, done judged against the
task's text and its tests. The send queue and the claim's kept goal mode are real files
on this test's isolated home; the goal engine is ``contract_fakes.FakeGoals``.

Killing mutation (recorded red in the commit body): ``goal_turns.arm`` drops ``max_turns`` →
``test_a_run_takes_at_most_upstreams_default_passes`` red.
"""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.chat_turn import chat_goal
from agent_runtime.install_roots import roots
from agent_runtime.work import until_done
from agent_runtime.work.boards.work_store.executor import Assignment, GoalMode
from agent_runtime.work.boards.work_store.models import Brief
from agent_runtime.work import RowRef
from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor

from tests.agent_runtime.work_engine_support import queue_on
from tests.agent_runtime.work_store.contract_fakes import FakeGoals

ROOT = "persona_chat_root_until_done"
REF = RowRef("repo", "q.md", "RT-A")


class _Instances:
    def get(self, instance_id):
        return SimpleNamespace(id=instance_id, persona_id="neko", runtime_root=str(roots.store_root()))


def _started(monkeypatch, request_id="run-1", **brief):
    goals = FakeGoals()
    queue_on(monkeypatch, lambda store, **_: ROOT)
    executor = PersonaTurnExecutor(instances=_Instances(), goals=goals)
    brief = Brief(title="Sweep the inbox", objective="Sweep the inbox\n\nAnswer every thread.", **brief)
    run = executor.start_from(Assignment((REF,), "inst-1", brief, request_id, goal_mode=GoalMode.UNTIL_DONE), {})
    return executor, goals(ROOT), run


def test_a_run_takes_at_most_upstreams_default_passes(monkeypatch):
    from hermes_cli.goals import DEFAULT_MAX_TURNS

    assert chat_goal.MAX_PASSES == DEFAULT_MAX_TURNS
    _executor, goal, _run = _started(monkeypatch, tests=("pytest tests/inbox",))
    assert goal.state.max_turns == DEFAULT_MAX_TURNS, "the run states its own cap; a configured default cannot widen it"
    assert goal.state.goal == "Sweep the inbox\n\nAnswer every thread." and goal.gates == ["pytest tests/inbox"]


def test_the_goal_mode_words_are_the_contracts():
    assert set(until_done.GOAL_MODES) == {mode.value for mode in GoalMode}, "the store's words are the contract's"


def test_done_is_judged_against_the_tasks_text_and_the_tests_its_body_names():
    body = "Answer every thread.\n\n- **Tests:** `pytest tests/inbox`, `ruff check`\nTest: `make smoke`\nSee `notes.md`."
    assert until_done.objective("Sweep the inbox", body).startswith("Sweep the inbox\n\nAnswer every thread.")
    assert until_done.objective("Sweep the inbox", "") == "Sweep the inbox"
    assert until_done.gate_commands(body) == ("pytest tests/inbox", "ruff check", "make smoke")
    assert until_done.gate_commands("no tests named, only `a span`") == ()
