"""``runtime.prompt_context.chat``: Eternia reads one chat's current prompt context with one call.

Driven through the serve dispatcher (the frame Eternia sends) over rows written by the one
persist chokepoint, so the answer is what the context breakdown gets, with no snapshot frame.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.prompt_observability import prompt_observability_dir
from agent_runtime.chat_tools import REASON_SCOPE_DENIED
from agent_runtime.vocabulary import UNKNOWN_CALLER
from agent_runtime.prompt_observability.context_store import persist_context_row
from agent_runtime.serve import ERR_INVALID_PARAMS, RpcContext

METHOD = "runtime.prompt_context.chat"


def _persist(context_id: str, instance: str, session: str, used: int) -> None:
    persist_context_row(
        {"context_id": context_id, "persona_instance_id": instance, "persona_id": "neko_supervisor",
         "session_id": session, "context_budget": {"used_tokens": used}},
        store_catalog=lambda ref, rows: None,
    )


def _call(params: dict, context: RpcContext | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "pc", "method": METHOD, "params": params}, context=context)


@pytest.fixture
def two_chats():
    _persist("ctx-a-old", "inst-a", "chat-1", 100)
    _persist("ctx-a-new", "inst-a", "chat-1", 250)
    _persist("ctx-b", "inst-b", "chat-2", 7)


def test_a_chat_answers_its_newest_prompt_context(two_chats):
    result = _call({"persona_instance_id": "inst-a", "session_id": "chat-1"})["result"]
    assert result["context_id"] == "ctx-a-new"
    assert result["context_budget"] == {"used_tokens": 250}
    assert "found" not in result  # the row itself, as runtime.prompt_context.show answers it


@pytest.mark.parametrize(("params", "case"), [
    ({"persona_instance_id": "inst-a", "session_id": "chat-none"}, "a chat with no context"),
    ({"persona_instance_id": "inst-a", "session_id": "chat-2"}, "another agent's chat"),
    ({"persona_instance_id": "inst-b", "session_id": "chat-1"}, "another agent's chat, the other way"),
])
def test_a_chat_with_no_context_of_its_own_answers_not_found(two_chats, params, case):
    answer = _call(params)["result"]
    assert answer.pop("read_revision") > 0
    assert answer == {"found": False, **params}, case


def test_a_pointer_at_a_vanished_row_answers_the_lanes_older_row(two_chats):
    (prompt_observability_dir() / "ctx-a-new.json").unlink()
    assert _call({"persona_instance_id": "inst-a", "session_id": "chat-1"})["result"]["context_id"] == "ctx-a-old"


def test_no_index_yet_answers_not_found():
    assert _call({"persona_instance_id": "inst-a", "session_id": "chat-1"})["result"]["found"] is False


@pytest.mark.parametrize(("params", "field"), [
    ({"session_id": "chat-1"}, "persona_instance_id"),
    ({"persona_instance_id": "inst-a"}, "session_id"),
    ({"persona_instance_id": "inst-a", "session_id": "  "}, "session_id"),
    ({"persona_instance_id": 7, "session_id": "chat-1"}, "persona_instance_id"),
])
def test_both_keys_are_required(params, field):
    error = _call(params)["error"]
    assert (error["code"], error["data"]["field"]) == (ERR_INVALID_PARAMS, field)


def test_the_console_tier_refuses_an_unknown_caller(two_chats):
    denied = _call({"persona_instance_id": "inst-a", "session_id": "chat-1"}, RpcContext(caller=UNKNOWN_CALLER))
    assert denied["error"]["data"]["reason"] == REASON_SCOPE_DENIED
