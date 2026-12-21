"""The small read Eternia polls instead of the snapshot frame: an agent's prompt revision.

Row RT-PKG-ETERNIA-READS-AN-AGENTS-PROMPT-REVISION-WITH-ONE-CALL, pinned through its registered method.
"""
from __future__ import annotations
from agent_runtime.chats import add_instance

import hashlib

import pytest

from agent_runtime.serve import serve_rpc
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona  # noqa: F401 -- a fixture


def _call(method: str, params: dict | None = None) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})


def _result(method: str, params: dict | None = None) -> dict:
    reply = _call(method, params)
    assert "error" not in reply, reply
    return reply["result"]


@pytest.fixture
def chatting_agent(isolate_agent_runtime_root, dev_persona):
    """A placed agent bound to a chat that exists in the chat store, and a writer on that store."""

    from agent_runtime.chats import SessionDbAccess, open_chat_session_db
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import persona_chat_session_id_for
    from agent_runtime.chats import ensure_persona_chat_session

    store = PersonaInstanceStore()
    agent = add_instance(store, persona_id="dev", placement_id="prompt_agent_1", display_name="Prompt Agent")
    session_id = persona_chat_session_id_for(agent.id)
    store.patch_fields(agent.id, default_chat_session_id=session_id)
    db = open_chat_session_db(access=SessionDbAccess.WRITE)
    assert ensure_persona_chat_session(session_db=db, session_id=session_id, persona_id="dev", required=True)
    yield agent.id, session_id, db
    db.close()


def test_an_agents_prompt_revision_moves_with_its_system_prompt(chatting_agent):
    """KILLING MUTATION (seen red): ``read_prompt_revision`` answering no ``system_prompt_hash`` (the
    revision no longer moves when the stored system prompt does)."""

    from agent_runtime.upstream_doors import session_store

    agent_id, session_id, db = chatting_agent
    before = _result("runtime.prompt_observability.revision", {"instance_id": agent_id})["revision"]
    assert before == {"persona_instance_id": agent_id, "session_id": session_id, "context_id": None,
                      "system_prompt_hash": None, "revision": before["revision"]}

    session_store(db).sessions.update_system_prompt(session_id, "You are the first prompt.")
    first = _result("runtime.prompt_observability.revision", {"instance_id": agent_id})["revision"]
    session_store(db).sessions.update_system_prompt(session_id, "You are the second prompt.")
    second = _result("runtime.prompt_observability.revision", {"instance_id": agent_id})["revision"]
    again = _result("runtime.prompt_observability.revision", {"instance_id": agent_id})["revision"]

    assert first["system_prompt_hash"] == hashlib.sha256(b"You are the first prompt.").hexdigest()[:16]
    assert len({before["revision"], first["revision"], second["revision"]}) == 3
    assert again == second


@pytest.mark.parametrize("params,code", [({"instance_id": "personainst_nobody"}, 4001), ({}, -32602),
                                         ({"instance_id": "a", "x": 1}, -32602)])
def test_a_prompt_revision_of_no_agent_is_refused(isolate_agent_runtime_root, params, code):
    assert _call("runtime.prompt_observability.revision", params)["error"]["code"] == code
