"""Two accounts' phones paired with one computer, over the real device listener: each reads and changes only its own
account's chats, and only this computer's own console may ask for everybody's."""

from __future__ import annotations

import json
from contextlib import closing

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_tools import ChatToolPermissionStore
from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.vocabulary import CALLER_PEER, LOCAL_CONSOLE, UNKNOWN_CALLER, RpcCaller
from tests.agent_runtime.peer_calls._bound_computer import caller_context
from tests.agent_runtime.test_instance_history import OTHER, OWNER, _computer, create
from tests.agent_runtime.test_serve_gateway_lane import (  # noqa: F401 - the fixture
    _rpc, device_client, gateway_on, loopback_client, running_serve)
from tests.agent_runtime.test_serve_rpc_agent_create import _seed_workspace
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, placed_agent, qa_persona  # noqa: F401 - fixtures

LIST = "runtime.operator.conversation.list"


def _phone(account):
    root = roots.store_root()
    code = mint_pairing_code(root, name="phone", client_scope=account)
    return redeem_pairing_code(root, code.code, **hello_fields())


@pytest.mark.timeout(120)  # a serve, its listener and three clients
def test_a_device_reaches_only_its_accounts_chats(placed_agent, gateway_on, monkeypatch):  # noqa: F811
    install = ensure_install_identity(roots.store_root()).install_id
    seat = placed_agent["persona_instance_id"]
    chats = {OWNER: create(placed_agent, "own"), OTHER: create(placed_agent, "other", OTHER)}
    PersonaInstanceStore().patch_fields(seat, default_chat_session_id=chats[OTHER], current_chat_goal="their plan")
    workspace = PersonaInstanceStore().get(seat).workspace_id
    monkeypatch.setattr("agent_runtime.shared_chats.shared_sessions_of", lambda _home: sorted(chats.values()))
    grant = {"persona_id": PERSONA, "mode": "read_only", "reason": "test"}

    def asks(client, method, **params):
        frame = _rpc(client, method, params)
        return frame.get("result") or frame["error"]["data"]

    def listed(client, **params):
        page = asks(client, LIST, install_id=install, all_accounts=True, **params)
        assert "conversations" in page, page
        return page

    with running_serve() as serve, loopback_client(serve) as console:
        # MUTATION: hand the parameter on for a device and the owner's phone reads the other account's chat.
        assert set(chats.values()) <= {row["session_id"] for row in listed(console)["conversations"]}
        for account, foreign in ((OWNER, OTHER), (OTHER, OWNER)):
            with device_client(serve, _phone(account)) as (phone, _hello):
                rows = listed(phone, limit=1)
                assert [row["session_id"] for row in rows["conversations"]] == [chats[account]]
                assert rows["next_cursor"] is None  # nor does a page say there are more
                assert listed(phone, archived_only=True)["conversations"] == []
                asked, plain = listed(phone), asks(phone, LIST, install_id=install)
                assert [row.keys() for row in asked["conversations"]] == [row.keys() for row in plain["conversations"]]
                assert chats[foreign] not in json.dumps(asked)

                for read in (asks(phone, "runtime.agent.directory"),
                             asks(phone, "runtime.persona.instance.detail", instance_id=seat)):
                    assert seat in json.dumps(read), read
                    assert ("their plan" in json.dumps(read)) is (account == OTHER)
                shown = asks(phone, "runtime.workspace.slots.show", workspace_id=workspace)
                assert shown["shared_chats"] == [chats[account]]

                for verb in ("preview", "set"):
                    refused = asks(phone, f"runtime.persona.permission.{verb}", session_id=chats[foreign],
                                   **{**grant, **({} if verb == "set" else {"reason": ""})})
                    assert refused.get("error_kind") == "conversation_owner_changed", refused
                assert ChatToolPermissionStore().get(persona_id=PERSONA, session_id=chats[foreign]) is None \
                    or foreign == OWNER  # which its own phone set above
                assert asks(phone, "runtime.persona.permission.set", session_id=chats[account], **grant)["ok"]
                idle = asks(phone, "runtime.schedule.arm", key="when-idle", action={
                    "type": "persona_prompt", "persona_instance_id": seat, "prompt": "go"},
                    trigger={"kind": "when_idle", "root": chats[foreign]})
                assert idle["reason"] == "conversation_owner_changed", idle
        assert asks(console, "runtime.persona.permission.set", session_id=chats[OTHER], **grant)["ok"]


def test_only_the_console_lists_every_accounts_chats(placed_agent, monkeypatch):  # noqa: F811
    """Every kind of caller, also one nobody thought of: past the gate or not, it never reads another account's."""
    create(placed_agent, "own")
    theirs = create(placed_agent, "other", OTHER)
    install = ensure_install_identity(roots.store_root()).install_id
    from agent_runtime.serve.rpc.serve_rpc import dispatch

    real = dispatch.authorize
    monkeypatch.setattr(dispatch, "authorize", lambda tier, caller, method: real(tier, LOCAL_CONSOLE, method=method))
    for caller in (LOCAL_CONSOLE, _computer("account"), UNKNOWN_CALLER, None, RpcCaller(kind="tomorrows"),
                   RpcCaller(kind=CALLER_PEER, peer_install_id="inst")):
        context = RpcContext(caller=caller) if caller is None or caller.kind == "tomorrows" else caller_context(caller)
        frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": LIST, "params": {
            "install_id": install, "client_scope": OWNER, "all_accounts": True}}, context)
        assert (theirs in json.dumps(frame)) is (caller == LOCAL_CONSOLE), caller


@pytest.mark.timeout(120)  # a serve, its listener and a client
def test_a_new_agent_is_never_bound_to_another_accounts_chat(placed_agent, gateway_on):  # noqa: F811
    """The session owner names a chat with an id that says no agent, in its profile's own store."""
    from hermes_cli.profiles import create_profile, get_profile_dir
    from persistence.conversation.sessions import NewSession
    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.chats import default_persona_session_db

    seat, theirs = placed_agent["persona_instance_id"], "local-0123456789abcdef"
    create_profile("neko", no_alias=True, no_skills=True)
    with open_persistence(profile_scope(home=get_profile_dir("neko"))) as db:
        db.sessions.create(NewSession(session_id=theirs, source="gui", model_config={
            "client_scope": OTHER, "persona_id": PERSONA, "persona_instance_id": seat, "mission_chat_root_id": theirs}))
    before = {item.id: item.default_chat_session_id for item in PersonaInstanceStore().list_all()}
    with running_serve() as serve, device_client(serve, _phone(OWNER)) as (phone, _hello):
        named = {"persona_id": PERSONA, "display_name": "Mine"}
        refused = _rpc(phone, "runtime.persona.instance.create", {**named, "session_id": theirs})
        assert refused["error"]["data"]["error_kind"] == "conversation_owner_changed", refused
        assert {item.id: item.default_chat_session_id for item in PersonaInstanceStore().list_all()} == before
        with closing(default_persona_session_db()) as head:
            assert head.sessions.get(theirs) is None
        assert "result" in _rpc(phone, "runtime.persona.instance.create", {**named, "session_id": "local-fedcba9876543210"})
