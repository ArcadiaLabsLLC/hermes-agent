"""RT-SERVE-CHAT-DROPS-THE-PLAN-WRITE: a plan the agent writes in a served chat reaches Eternia.

Seen live 2026-11-14: three ``todo_list`` writes in a Mission Control chat on a serve
produced ``run.tool.finished`` events with NO ``todo_state`` — the progress sink's
allow-list (``progress_payload._SAFE_PROGRESS_KEYS``) had never named it, so the live tool
element and the saved turn carried no plan, nested or flat. The sink now admits it
through the saved-turn bound only (``mission_chat_turns.safe_todo_state``) with secret
values scrubbed; anything not a list is dropped. Pinned through the real chain:
producer -> ``ChatProgressSink`` -> stream emitter element -> saved turn.

KILLING MUTATION: drop the ``"todo_state"`` row from ``_PROGRESS_FIELD_RULES`` —
``test_a_nested_plan_write_reaches_the_live_element_and_the_saved_turn`` goes red
(KeyError: the element has no ``todo_state``), all three red. Skipping the value scrub in
``progress._safe_plan`` (``return plan``) reds ``test_only_the_bounded_plan_shape_passes_the_sink``.
"""
from __future__ import annotations

from agent_runtime.agents import safe_progress_payload

NESTED = [
    {"id": "build", "content": "Build the conversion", "status": "in_progress"},
    {"id": "convert", "content": "Convert saved documents", "status": "pending", "parent": "build"},
    {"id": "ship", "content": "Ship it", "status": "pending"},
]


def test_only_the_bounded_plan_shape_passes_the_sink():
    secret = "sk-ant-api03-" + "A" * 40
    safe = safe_progress_payload("run.tool.finished", {"tool_name": "todo", "todo_state": [
        {"id": "a", "content": f"use {secret} now", "status": "pending", "note": "free form"},
        {"id": "b", "content": "two", "status": "shipping", "parent": "a"},
        {"id": "c", "content": "three", "status": "pending", "parent": "nowhere"},
        "not an item",
    ]})
    assert safe["todo_state"] == [
        {"id": "a", "content": "use «redacted:sk-…» now", "status": "pending"},
        {"id": "b", "content": "two", "status": "pending", "parent": "a"},
        {"id": "c", "content": "three", "status": "pending"},
    ]
    assert secret not in repr(safe)
    for not_a_plan in ("free text", {"todos": NESTED}, 7):
        assert "todo_state" not in safe_progress_payload("run.tool.finished", {"todo_state": not_a_plan})
