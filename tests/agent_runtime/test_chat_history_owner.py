"""Reading a chat's messages checks which account owns it (row
``RT-PKG-READING-A-CHATS-MESSAGES-CHECKS-WHICH-ACCOUNT-OWNS-IT``).

Driven through ``serve_rpc.handle_request`` as a paired device: the dispatcher hands the device's
checked account down (``conversation_owner.checked_client_scope``) and every transcript read takes the
one owner rule (``chat_history.messages.chat_owner_refusal``). Same-install callers naming no
account keep their authority.
"""

from __future__ import annotations
from agent_runtime.chat_binding import bind_chat

import dataclasses
from contextlib import closing

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.agents import PersonaInstanceStore, persona_profiles
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.serve_methods import ERR_CONFLICT, RpcContext
from agent_runtime.upstream_doors import session_store, transcript_rows
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, RpcCaller
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.chat_seed import fixture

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
        "runtime.persona.chat.rule.set": {"session_id": session, "text": "Answer in French.", "expected_revision": 0},
    }


@pytest.mark.parametrize("method", ["runtime.persona.chat.rule.set"])
def test_a_device_of_another_account_cannot_read_the_chat(tmp_path, monkeypatch, method):
    """Kill-mutation: ``return None`` before ``require_session_owner`` in ``chat_owner_refusal`` -> the
    rule is written and the context row answers account B, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    error = _call(method, _reads(target)[method], _device(monkeypatch, ACCOUNT_B))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed", error


@pytest.mark.parametrize("owner", [ACCOUNT_A, None], ids=["own", "untagged"])
def test_a_device_reads_its_own_accounts_chat_and_an_untagged_one(tmp_path, monkeypatch, owner):
    """Kill-mutation: refuse every scoped read in ``chat_owner_refusal`` -> red."""
    target = _chat(tmp_path, monkeypatch, owner)
    device = _device(monkeypatch, ACCOUNT_A)
    for method, params in _reads(target).items():
        assert "result" in (reply := _call(method, params, device)), (method, reply)


def test_a_same_install_caller_naming_no_account_reads_any_chat(tmp_path, monkeypatch):
    """Kill-mutation: answer a refusal for ``client_scope is None`` in ``chat_owner_refusal`` -> the
    install's own console is refused its chat, red."""
    target = _chat(tmp_path, monkeypatch, ACCOUNT_A)
    for method, params in _reads(target).items():
        assert "result" in (reply := _call(method, params, _console())), (method, reply)


def test_the_signed_in_console_reads_only_its_accounts_chat(tmp_path, monkeypatch):
    """This computer's console is the operator, yet a chat answers by the account the console names."""
    from agent_runtime.rpc_methods.artifact_readers import artifact_reader

    chat = _chat(tmp_path, monkeypatch, ACCOUNT_A)["session_id"]
    reads = [artifact_reader({"client_scope": scope} if scope else {}, _console()).admits(chat)
             for scope in (ACCOUNT_A, ACCOUNT_B, None)]
    assert reads == [True, False, True]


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


def test_a_device_reads_a_files_name_in_its_chats_row(tmp_path, monkeypatch):
    """The chat by its id, the words a branch starts from and the list of pictures, answered off the reader loop. This
    computer's own console still has the path to open."""
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
    from tests._downstream.state_db_scope import seed_chat_message

    target, shot = _chat(tmp_path, monkeypatch, ACCOUNT_A), tmp_path / "far" / "a.png"
    shot.parent.mkdir()
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"y" * 40)
    seed_chat_message(target["session_id"], f"look\nMEDIA:{shot}", role="user")
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        db.sessions.set_title(target["session_id"], "about MEDIA:/gone/t.png")
        row_id = transcript_rows(db, target["session_id"])[-1]["id"]
    asked = {"runtime.persona.chat.get": {"session_id": target["session_id"]}, "runtime.media.index": {},
             "runtime.operator.conversation.history.preview": {**target, "action": "branch", "row_id": row_id}}

    def read(context):
        later = []
        context = dataclasses.replace(context, spawn_reply=lambda build: later.append(build()) or True)
        said = {method: _call(method, params, context) for method, params in asked.items()}
        assert later
        return {**said, "later": later}

    told, own = read(_device(monkeypatch, ACCOUNT_A)), read(_console())
    assert "/gone" not in str(told) and str(shot.parent) not in str(told) and "look\\n[Attached: a.png]" in str(told)
    # What is pushed reads the same, a message stored in parts too, and gives no picture's address.
    pushed, parts = [], [{"type": "text", "text": "look\nMEDIA:/gone/t.png"}, {"type": "image_url", "image_url": {"url": "/gone/t.png"}}]
    _call("runtime.operator.conversation.approvals.subscribe", target, dataclasses.replace(
        _device(monkeypatch, ACCOUNT_A), connection_key="phone", emit=pushed.append))
    # MUTATION: emit the frame as it came in ``_delivered_while`` and the title and the parts have the path.
    CHAT_APPROVAL_SUBSCRIPTIONS.publish(target["session_id"], {
        "session_id": target["session_id"], "title": "about MEDIA:/gone/t.png", "message": {"role": "user", "content": parts}})
    assert [(frame["params"]["title"], frame["params"]["message"]["content"]) for frame in pushed] == [
        ("about", [{"type": "text", "text": "look\n[Attached: t.png]"}])]
    assert "/gone/t.png" in str(own) and str(own).count(str(shot)) == 2  # the draft and the list
