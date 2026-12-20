"""Two small reads Eternia polls instead of the snapshot frame: an agent's prompt revision, and the settled
agent requests (dispatches) since a revision.

Rows RT-PKG-ETERNIA-READS-AN-AGENTS-PROMPT-REVISION-WITH-ONE-CALL and
RT-PKG-ETERNIA-READS-AN-ACCOUNTS-SETTLED-DISPATCHES-WITH-ONE-CALL-NOT-THE-FRAME, each pinned through its
registered method.
"""
from __future__ import annotations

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
    agent = store.add_instance(persona_id="dev", placement_id="prompt_agent_1", display_name="Prompt Agent")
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


def _settled(dispatch_id: str, sender_session: str, *, state: str = "completed", notify: bool = False) -> None:
    from agent_runtime.running_work import writes

    writes.record_dispatch(dispatch_id=dispatch_id, sender_session_id=sender_session, sender_persona_id="dev",
                           target_persona="qa", notify_operator=notify)
    assert writes.record_completion(dispatch_id, state=state, reply="done")


def test_an_agents_settled_dispatches_are_its_own_since_a_revision(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): ``read_settled_dispatches`` dropping the sender test (the other agent's
    dispatch joins)."""

    from agent_runtime.vocabulary import persona_chat_session_id_for

    mine, theirs = persona_chat_session_id_for("personainst_mine_1"), persona_chat_session_id_for("personainst_theirs_1")
    _settled("dispatch_a", mine, notify=True)
    _settled("dispatch_b", theirs)
    _settled("dispatch_c", mine, state="error")

    answer = _result("runtime.work.dispatches.settled", {"persona_instance_id": "personainst_mine_1"})
    assert [(row["dispatch_id"], row["state"], row["notify_operator"]) for row in answer["rows"]] == [
        ("dispatch_c", "error", False), ("dispatch_a", "completed", True)]
    assert {row["persona_instance_id"] for row in answer["rows"]} == {"personainst_mine_1"}
    assert {row["session_id"] for row in answer["rows"]} == {mine}
    assert set(answer["rows"][0]) == {"dispatch_id", "persona_instance_id", "session_id", "state",
                                      "notify_operator", "completed_at"}

    unchanged = _result("runtime.work.dispatches.settled",
                        {"persona_instance_id": "personainst_mine_1", "since_revision": answer["revision"]})
    assert unchanged == {"rows": [], "revision": answer["revision"]}
    _settled("dispatch_d", mine)
    later = _result("runtime.work.dispatches.settled",
                    {"persona_instance_id": "personainst_mine_1", "since_revision": answer["revision"]})
    assert [row["dispatch_id"] for row in later["rows"]] == ["dispatch_d"]
    assert len(_result("runtime.work.dispatches.settled")["rows"]) == 4


@pytest.mark.parametrize("params", [{"since_revision": "yesterday"}, {"persona_instance_id": 7}, {"scope": "all"}])
def test_a_bad_settled_dispatches_param_is_refused(isolate_agent_runtime_root, params):
    assert _call("runtime.work.dispatches.settled", params)["error"]["code"] == -32602
