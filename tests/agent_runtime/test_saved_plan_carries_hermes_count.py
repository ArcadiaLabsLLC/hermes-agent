"""RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT: a saved plan carries Hermes' own progress count.

``tool_payloads.todo_plan_progress`` counted a plan only for the running turn's row; the ``todo_list``
finished frame and the saved turn element carried the list alone, so Eternia summed a reopened chat's
plan in Dart. The producer now puts the count beside the list, the progress sink admits it through the
saved-turn bound (``mission_chat_turns.safe_plan_progress``), the live ``tool.finished`` frame carries it
and the turn store saves it. Pinned through the real chain: producer -> ``ChatProgressSink`` -> stream
emitter -> saved turn.

KILLING MUTATIONS: drop the ``"plan_progress"`` row from ``_PROGRESS_FIELD_RULES`` (or stop the producer setting it)
-> ``test_a_reopened_plan_arrives_with_hermes_count_and_follows_a_step`` red; drop the persist in
``records._tool_fields`` -> the same test red on the saved element; skip the scrub in
``progress._safe_plan_count`` -> ``test_only_a_whole_count_passes_the_sink`` red.
"""
from __future__ import annotations

from agent_runtime.agents import safe_progress_payload

def test_only_a_whole_count_passes_the_sink():
    secret = "sk-ant-api03-" + "A" * 40
    safe = safe_progress_payload("run.tool.finished", {"plan_progress": {
        "done": 1, "total": 2, "current": f"use {secret}", "current_index": 2, "extra": "dropped"}})
    assert safe["plan_progress"] == {"done": 1, "total": 2, "current": "use «redacted:sk-…»", "current_index": 2}
    for not_a_count in ({"done": 3, "total": 2}, {"done": 0, "total": 0}, {"done": "1", "total": 2}, [1, 2], "1/2"):
        assert "plan_progress" not in safe_progress_payload("run.tool.finished", {"plan_progress": not_a_count})
