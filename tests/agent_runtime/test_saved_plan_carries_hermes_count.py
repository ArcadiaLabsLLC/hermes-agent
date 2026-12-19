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

from agent_runtime.store import EventLog
from agent_runtime.chat_turn import mission_chat_turn_record, persist_mission_chat_turn
from agent_runtime.agents import ChatProgressSink, _safe_progress_payload
from agent_runtime.chat_turn import todo_plan_progress
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload
from agent_runtime.chat_turn.engine import chat_frame_emitter
from tools.todo_tool import TodoStore, todo_tool

SESSION = "persona_chat_personainst_dev_plan_count_00000000001"


def _plan(build: str, convert: str) -> list[dict]:
    return [
        {"id": "build", "content": "Build the conversion", "status": build},
        {"id": "convert", "content": "Convert saved documents", "status": convert, "parent": "build"},
        {"id": "ship", "content": "Ship it", "status": "pending"},
    ]


def _write_and_reopen(turn: str, todos: list[dict]) -> tuple[dict, dict]:
    """One plan write through the serve's chain: the live ``tool.finished`` frame and the saved element."""
    frames: list[dict] = []
    emitter = chat_frame_emitter._ChatProtocolV2Emitter(turn_id=turn, client_message_id=turn, emit_frames=False)
    emitter._emit_chat_frame = frames.append
    sink = ChatProgressSink(session_id=SESSION, persona_id="dev", turn_id=turn, event_log=EventLog(),
                            on_trace=emitter.progress)
    sink.emit("run.tool.started", {"tool_name": "todo_list", "tool_call_id": "call_1"})
    finished = _tool_finished_payload("run.tool.finished", "todo_list", duration=0.1, is_error=False,
                                      result=todo_tool(todos, store=TodoStore()), invocation={"todos": todos})
    finished["tool_call_id"] = "call_1"
    sink.emit("run.tool.finished", finished)
    [frame] = [item for item in frames if item.get("type") == "tool.finished"]
    elements = [element for element in emitter.elements if element.get("kind") == "tool"]
    persist_mission_chat_turn(session_id=SESSION, client_message_id=turn, turn_id=turn, elements=elements,
                              state="executing", write_ahead=True, metadata={"root_chat_session_id": SESSION})
    record = mission_chat_turn_record(session_id=SESSION, client_message_id=turn)
    [saved] = [item for item in record["elements"] if item.get("kind") == "tool"]
    return frame, saved


def test_a_reopened_plan_arrives_with_hermes_count_and_follows_a_step(isolate_agent_runtime_root):
    working = _plan("in_progress", "pending")
    frame, saved = _write_and_reopen("turn-count-1", working)
    expected = todo_plan_progress(working)
    assert expected == {"done": 0, "total": 3, "current": "Build the conversion", "current_index": 1}
    assert frame["plan_progress"] == expected
    assert saved["plan_progress"] == expected

    moved = _plan("completed", "in_progress")
    frame, saved = _write_and_reopen("turn-count-2", moved)
    assert saved["plan_progress"] == frame["plan_progress"] == {
        "done": 1, "total": 3, "current": "Convert saved documents", "current_index": 2}


def test_a_cleared_plan_carries_no_count(isolate_agent_runtime_root):
    frame, saved = _write_and_reopen("turn-count-cleared", [])
    assert frame["todo_state"] == [] and "plan_progress" not in frame
    assert saved["todo_state"] == [] and "plan_progress" not in saved


def test_only_a_whole_count_passes_the_sink():
    secret = "sk-ant-api03-" + "A" * 40
    safe = _safe_progress_payload("run.tool.finished", {"plan_progress": {
        "done": 1, "total": 2, "current": f"use {secret}", "current_index": 2, "extra": "dropped"}})
    assert safe["plan_progress"] == {"done": 1, "total": 2, "current": "use «redacted:sk-…»", "current_index": 2}
    for not_a_count in ({"done": 3, "total": 2}, {"done": 0, "total": 0}, {"done": "1", "total": 2}, [1, 2], "1/2"):
        assert "plan_progress" not in _safe_progress_payload("run.tool.finished", {"plan_progress": not_a_count})
