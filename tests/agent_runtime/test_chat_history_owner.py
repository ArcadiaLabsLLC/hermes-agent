"""Reading a chat's messages checks which account owns it (row
``RT-PKG-READING-A-CHATS-MESSAGES-CHECKS-WHICH-ACCOUNT-OWNS-IT``).

Driven through ``serve_rpc.handle_request`` as a paired device: the dispatcher hands the device's
checked account down (``conversation_owner.checked_client_scope``) and every transcript read takes the
one owner rule (``persona_chat_history.messages.chat_owner_refusal``). Same-install callers naming no
account keep their authority.
"""

from __future__ import annotations
from agent_runtime.chats import bind_chat

from contextlib import closing

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.agents import PersonaInstanceStore, persona_profiles
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.serve import ERR_CONFLICT, RpcContext
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import fixture

ACCOUNT_A, ACCOUNT_B = "a" * 64, "b" * 64


def _device(monkeypatch, bound: str) -> RpcContext:
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", bound))
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id="dev_1", device_tier="console"))


def _console() -> RpcContext:
    return RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="c", transport="socket"))


def _call(method: str, params: dict, context: RpcContext) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)


def _chat(tmp_path, monkeypatch, owner: str | None) -> dict:
    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    if owner is not None:
        with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
            session_store(db).sessions.patch_model_config(target["session_id"], {"client_scope": owner})
    return target


def _reads(target: dict) -> dict[str, dict]:
    session = target["session_id"]
    return {
        "runtime.persona.chat.history": {"session_id": session},
        "runtime.persona.chat.history.search": {"session_id": session, "query": "message"},
        "runtime.prompt_context.chat": {"session_id": session, "persona_instance_id": target["persona_instance_id"]},
    }


@pytest.mark.parametrize("method", ["runtime.persona.chat.history", "runtime.persona.chat.history.search",
                                    "runtime.prompt_context.chat"])
def test_a_device_of_another_account_cannot_read_the_chat(tmp_path, monkeypatch, method):
    """Kill-mutation: ``return None`` before ``require_session_owner`` in ``chat_owner_refusal`` -> the
    page, the hits and the context row answer account B, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    error = _call(method, _reads(target)[method], _device(monkeypatch, ACCOUNT_B))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed", error


@pytest.mark.parametrize("owner", [ACCOUNT_A, None], ids=["own", "untagged"])
def test_a_device_reads_its_own_accounts_chat_and_an_untagged_one(tmp_path, monkeypatch, owner):
    """Kill-mutation: refuse every scoped read in ``chat_owner_refusal`` -> red."""
    target = _chat(tmp_path, monkeypatch, owner)
    device = _device(monkeypatch, ACCOUNT_A)
    page = _call("runtime.persona.chat.history", _reads(target)["runtime.persona.chat.history"], device)["result"]
    assert page["count"] == 40 and page["messages"][-1]["text"] == "Amelia message 43"
    hits = _call("runtime.persona.chat.history.search",
                 _reads(target)["runtime.persona.chat.history.search"], device)["result"]
    assert hits["count"] == 20


def test_a_same_install_caller_naming_no_account_reads_any_chat(tmp_path, monkeypatch):
    """Kill-mutation: answer a refusal for ``client_scope is None`` in ``chat_owner_refusal`` -> the
    install's own console is refused its chat, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    page = _call("runtime.persona.chat.history", {"session_id": target["session_id"]}, _console())["result"]
    assert page["count"] == 40


def test_a_device_of_another_account_sees_none_of_the_chats_turns_in_the_audit(tmp_path, monkeypatch):
    """Kill-mutation: answer ``True`` in ``turn_audit._readable_chats`` -> account B lists A's turn, red."""
    from agent_runtime import chat_turn

    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    record = {"turn_id": "t1", "client_message_id": "t1", "persona_instance_id": target["persona_instance_id"],
              "root_chat_session_id": target["session_id"], "started_at": "2026-12-12T00:00:00Z"}
    monkeypatch.setattr(chat_turn, "all_mission_chat_turn_records", lambda: [record])
    params = {"session_id": target["session_id"]}
    assert _call("runtime.chat.turn_audit", params, _device(monkeypatch, ACCOUNT_B))["result"]["count"] == 0
    assert _call("runtime.chat.turn_audit", params, _device(monkeypatch, ACCOUNT_A))["result"]["count"] == 1


def test_a_device_of_another_account_cannot_share_the_chat_into_a_workspace(tmp_path, monkeypatch):
    """Kill-mutation: drop the owner check in ``messages.share_owned_chat`` -> the chat is copied out, red."""
    from agent_runtime.shared_chats import workspace_chat_export as export
    import agent_runtime.workspaces as workspaces

    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    shared: list[str] = []
    monkeypatch.setattr(workspaces, "require_workspace", lambda value: str(value))
    monkeypatch.setattr(export, "share_workspace_chat", lambda home, session_id, *a, **k: shared.append(session_id) or {})
    params = {"workspace_id": "ws", "session_id": target["session_id"], "shared": True}
    error = _call("runtime.workspace.chat.share", params, _device(monkeypatch, ACCOUNT_B))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed", error
    assert shared == []
    assert "result" in _call("runtime.workspace.chat.share", params, _device(monkeypatch, ACCOUNT_A))
    assert shared == [target["session_id"]]


def _three_chats(tmp_path, monkeypatch) -> dict[str, dict]:
    """Account A's chat, account B's chat and an untagged one, each its own agent's, in one chat store."""
    home = tmp_path / "home"
    chats = {label: fixture(home, monkeypatch, f"Agent {label}", persona_id=f"agent_{label}")
             for label in ("a", "b", "untagged")}
    with closing(open_test_store(home / "state.db")) as db:
        for label, owner in (("a", ACCOUNT_A), ("b", ACCOUNT_B)):
            session_store(db).sessions.patch_model_config(chats[label]["session_id"], {"client_scope": owner})
    store = PersonaInstanceStore()
    for chat in chats.values():
        bind_chat(store, persona_id=chat["persona_id"], persona_instance_id=chat["persona_instance_id"],
                        session_id=chat["session_id"])
    return chats


def test_a_device_lists_none_of_another_accounts_chats(tmp_path, monkeypatch):
    """Row ``RT-PKG-A-PAIRED-DEVICES-CHAT-AND-AGENT-LISTS-SHOW-ONLY-ITS-ACCOUNTS-CHATS``. Kill-mutation:
    drop the ``owner_admits`` arm in ``chat_list.read_persona_chat_list`` -> account B lists A's chat, red."""
    chats = _three_chats(tmp_path, monkeypatch)

    def listed(params: dict, context: RpcContext) -> set[str]:
        return {row["session_id"] for row in _call("runtime.persona.chat.list", params, context)["result"]["chats"]}

    device_b = _device(monkeypatch, ACCOUNT_B)
    assert listed({}, device_b) == {chats["b"]["session_id"], chats["untagged"]["session_id"]}
    assert listed({"persona_instance_id": chats["a"]["persona_instance_id"]}, device_b) == set()
    assert listed({"persona_instance_id": chats["b"]["persona_instance_id"]}, device_b) == {chats["b"]["session_id"]}
    assert listed({}, _console()) == {chat["session_id"] for chat in chats.values()}


def test_a_device_cannot_read_another_accounts_chat_trace(tmp_path, monkeypatch):
    """Kill-mutation: skip the ``chat_owner_refusal`` check in ``messages.read_owned_persona_chat_trace`` ->
    account B reads A's agent's trace, red."""
    chats = _three_chats(tmp_path, monkeypatch)
    params = {"persona_instance_id": chats["a"]["persona_instance_id"]}
    error = _call("runtime.persona.chat.trace", params, _device(monkeypatch, ACCOUNT_B))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed", error
    for context in (_device(monkeypatch, ACCOUNT_A), _console()):
        trace = _call("runtime.persona.chat.trace", params, context)["result"]["trace"]
        assert trace["session_id"] == chats["a"]["session_id"]
    untagged = {"persona_instance_id": chats["untagged"]["persona_instance_id"]}
    assert "result" in _call("runtime.persona.chat.trace", untagged, _device(monkeypatch, ACCOUNT_B))


def test_the_agent_list_says_role_profile_and_loaded_chat(tmp_path, monkeypatch):
    """Row ``RT-PKG-THE-AGENT-LIST-ROWS-SAY-EACH-AGENTS-ROLE-PROFILE-AND-LOADED-CHAT``. Kill-mutations: keep
    every pointer in ``roster.read_persona_instance_list`` -> account B reads A's chat id, red; drop the
    ``owner_admits`` arm in ``chat_list.readable_chat_ids`` -> the same, red."""
    chats = _three_chats(tmp_path, monkeypatch)
    store = PersonaInstanceStore()

    def rows(context: RpcContext) -> dict[str, dict]:
        listed = _call("runtime.persona.instance.list", {}, context)["result"]["persona_instances"]
        return {row["persona_instance_id"]: row for row in listed}

    device_b = rows(_device(monkeypatch, ACCOUNT_B))
    for label, chat in chats.items():
        row, instance = device_b[chat["persona_instance_id"]], store.get(chat["persona_instance_id"])
        assert (row["role"], row["profile_id"]) == (instance.role, persona_profiles().get(instance.persona_id)) != (None, None)
        assert row["loaded_chat_session_id"] == (None if label == "a" else chat["session_id"])
    console = rows(_console())
    assert {console[chat["persona_instance_id"]]["loaded_chat_session_id"] for chat in chats.values()} == {
        chat["session_id"] for chat in chats.values()}
