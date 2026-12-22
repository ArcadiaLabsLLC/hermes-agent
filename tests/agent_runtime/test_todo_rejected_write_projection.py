"""RT-TODO-REJECTED-WRITE-PROJECTION: a refused todo write projects NO checklist.

``TodoStore.write`` keeps the previous list when it refuses; the finished payload and
the plan's count sent live beside the call (``tool_extra``) must not show the rejected
input in its place.
"""
from __future__ import annotations

from agent_runtime.chat_turn import tool_extra
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload
from tools.todo_tool import TodoStore, todo_tool


def _finished(result, invocation):
    return _tool_finished_payload("run.tool.finished", "todo", duration=0.1, is_error=False,
                                  result=result, invocation=invocation)


def test_a_rejected_write_leaves_the_prior_plan_and_projects_nothing():
    store = TodoStore()
    todo_tool([{"id": "a", "content": "existing", "status": "pending"}], store=store)
    rejected = {"todos": [{"id": "b", "content": "", "status": "pending"}]}

    result = todo_tool(rejected["todos"], store=store)

    assert '"error"' in result
    assert [item["content"] for item in store.read()] == ["existing"]
    assert "todo_state" not in _finished(result, rejected)
    assert "plan_progress" not in tool_extra("todo_list", rejected, result)


def test_an_accepted_write_projects_the_store_list():
    store = TodoStore()  # positive control: same shape, accepted
    invocation = {"todos": [{"id": "b", "content": "next", "status": "in_progress"}]}
    result = todo_tool(invocation["todos"], store=store)
    payload = _finished(result, invocation)
    assert payload["todo_state"] == [{"id": "b", "content": "next", "status": "in_progress"}]
    assert tool_extra("todo_list", invocation, result)["plan_progress"]["total"] == 1


def test_an_explicit_successful_empty_write_still_clears():
    store = TodoStore()
    todo_tool([{"id": "a", "content": "existing", "status": "pending"}], store=store)
    payload = _finished(todo_tool([], store=store), {"todos": []})
    assert payload["todo_state"] == []
