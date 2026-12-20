"""Eternia opens a chat from its id alone: ``runtime.persona.chat.get`` says which agent and workspace hold it.

Row RT-PKG-ETERNIA-FINDS-A-CHATS-AGENT-FROM-ITS-CHAT-ID-ALONE. Driven through ``serve_rpc.handle_request`` as a
paired device: the device's own chat and an untagged one answer their list row with the agent and workspace;
an unknown id and another account's chat both answer ``session_not_found``, alike. A chat older than the
recent page still answers (it is read by id).
"""

from __future__ import annotations

from persistence.conversation.messages import NewMessage

from contextlib import closing

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.serve import ERR_NOT_FOUND, RpcContext
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, RpcCaller
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import fixture

ACCOUNT_A, ACCOUNT_B = "a" * 64, "b" * 64


def _spawn(reply) -> bool:
    _spawn.last = reply()
    return True


def _get(monkeypatch, session_id: str, bound: str) -> dict:
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound))
    context = RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console"),
                         spawn_reply=_spawn)
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.persona.chat.get",
                                      "params": {"session_id": session_id}}, context)
    return _spawn.last if reply == {"deferred": True} else reply


def _not_found(reply: dict, session_id: str) -> bool:
    error = reply.get("error") or {}
    return error.get("code") == ERR_NOT_FOUND and error.get("data") == {"reason": "session_not_found",
                                                                         "session_id": session_id}


@pytest.fixture
def chats(tmp_path, monkeypatch):
    """The agent's bound chat (owned by A) and an old unbound chat of its (untagged), under newer chats."""

    from agent_runtime.chats import ensure_persona_chat_session

    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    old = target["session_id"].replace("123456abcdef", "0000000000ab")
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        session_store(db).sessions.patch_model_config(target["session_id"], {"client_scope": ACCOUNT_A})
        assert ensure_persona_chat_session(session_db=db, session_id=old, persona_id="builder", required=True)
        for index in range(60):
            newer = target["session_id"].replace("123456abcdef", f"{index + 1:012x}")
            assert ensure_persona_chat_session(session_db=db, session_id=newer, persona_id="builder",
                                               required=True)
            db.messages.append(newer, NewMessage(role="user", content="hello"))
    return target, old


def test_a_chat_is_found_by_its_id_alone(chats, monkeypatch):
    """KILLING MUTATIONS (each seen red): ``read_persona_chat`` dropping its ``owner_admits`` arm -> account B
    reads A's chat; not pinning the asked chat (``also_pinned`` empty) -> the old chat is not found."""

    target, old = chats
    own = _get(monkeypatch, target["session_id"], ACCOUNT_A)
    assert own["result"]["chat"] | {"updated_at": None} == {
        "session_id": target["session_id"], "persona_instance_id": target["persona_instance_id"],
        "persona_id": "builder", "workspace_id": "ws", "title": own["result"]["chat"]["title"], "state":
        own["result"]["chat"]["state"], "updated_at": None, "runtime_state": "unknown", "clarify_token": None,
        "holder_retired": False}

    untagged = _get(monkeypatch, old, ACCOUNT_B)["result"]["chat"]
    assert (untagged["session_id"], untagged["persona_instance_id"], untagged["workspace_id"]) == (
        old, target["persona_instance_id"], "ws")

    assert _not_found(_get(monkeypatch, target["session_id"], ACCOUNT_B), target["session_id"])
    assert _not_found(_get(monkeypatch, "persona_chat_nope", ACCOUNT_A), "persona_chat_nope")
