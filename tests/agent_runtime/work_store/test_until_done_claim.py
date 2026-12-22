"""``RT-WORK-CLAIM-RUNS-UNTIL-DONE``: a claim can ask its run to keep going until the task is done.

Owner ruling 2026-11-12: at most upstream's default goal budget of passes, 30 minutes per pass, a visible Stop, done judged against the
task's text and its tests. What the chat's owner is asked is read off a recorded one.
"""

from __future__ import annotations

from agent_runtime.chat_turn import chat_goal
from agent_runtime.work import PersonaTurnExecutor, RowRef, until_done
from agent_runtime.work.boards.work_store.executor import Assignment, GoalMode
from agent_runtime.work.boards.work_store.models import Brief
from tests.agent_runtime.chat_seed import agent_with_profile
from tests.agent_runtime.persona_instance_mint import mint_placed_instance
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)


def test_a_run_takes_at_most_upstreams_default_passes_and_its_gates_unless_they_are_off(recorded_owner):  # noqa: F811
    """Killing mutations: ``_submit_from`` drops ``max_turns``, ``acceptance`` or ``gates``, or gates whatever
    ``goal_gates`` says -> red."""
    from hermes_cli.goals import DEFAULT_MAX_TURNS

    assert chat_goal.MAX_PASSES == DEFAULT_MAX_TURNS
    agent_with_profile("neko")
    agent = mint_placed_instance("neko")
    brief = Brief(title="Sweep the inbox", objective="Sweep the inbox\n\nAnswer every thread.",
                  acceptance="the test is green", tests=("pytest tests/inbox",))
    for gated, gates in ((True, ("pytest tests/inbox",)), (False, ())):
        recorded_owner.goals.clear()
        run = PersonaTurnExecutor().submit_from(recorded_owner, Assignment(
            (RowRef("repo", "q.md", "RT-A"),), agent.id, brief, f"run-{gated}", goal_mode=GoalMode.UNTIL_DONE,
            goal_gates=gated), {})
        # The run states its own cap; a configured default cannot widen it.
        assert recorded_owner.goals == {run.root_session_id: {
            "objective": brief.objective, "acceptance": brief.acceptance, "gates": gates, "max_turns": DEFAULT_MAX_TURNS}}


def test_the_goal_mode_words_are_the_contracts():
    assert set(until_done.GOAL_MODES) == {mode.value for mode in GoalMode}, "the store's words are the contract's"


def test_done_is_judged_against_the_tasks_text_and_the_tests_its_body_names():
    body = "Answer every thread.\n\n- **Tests:** `pytest tests/inbox`, `ruff check`\nTest: `make smoke`\nSee `notes.md`."
    assert until_done.objective("Sweep the inbox", body).startswith("Sweep the inbox\n\nAnswer every thread.")
    assert until_done.objective("Sweep the inbox", "") == "Sweep the inbox"
    assert until_done.gate_commands(body) == ("pytest tests/inbox", "ruff check", "make smoke")
    assert until_done.gate_commands("no tests named, only `a span`") == ()
