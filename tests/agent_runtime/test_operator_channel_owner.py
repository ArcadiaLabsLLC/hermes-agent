"""An agent's operator channel carries only the chats the reader's account may read (row
``RT-PKG-A-CHANNEL-READ-FROM-A-PAIRED-DEVICE-CARRIES-ONLY-ITS-ACCOUNTS-CHAT``).

Through ``serve_rpc.handle_request`` over real stores: an agent placed in no workspace (every paired account reads
it, owner ruling 2026-12-18) whose bound chat has 44 messages and a tool call in its trace. The chat's owner is
written into its session row; a paired device's account is the one its pairing bound.
"""

from __future__ import annotations

import json
from contextlib import closing

import pytest

from hermes_time import now

from agent_runtime.chats import read_operator_channel
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.serve.rpc.serve_rpc import caller_scope
from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader
from agent_runtime.store import EventLog
from agent_runtime.upstream_doors import session_store
from agent_runtime.vocabulary import CALLER_DEVICE, CALLER_LOCAL_CONSOLE, Event, RpcCaller, to_jsonable
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.test_operator_conversation_attachment import fixture

OWNER, OTHER = "a" * 64, "b" * 64


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """The agent with its chat and one traced tool call; ``owner`` writes the chat's owner (``None``: untagged)."""

    target = fixture(tmp_path / "home", monkeypatch, "Amelia")
    EventLog().append(Event(ts=now(), type="run.tool.started", task_id=None, run_id=None, persona_id="builder",
                            payload={"tool_name": "terminal"}, session_id=target["session_id"]))
    monkeypatch.setattr(caller_scope, "device_identity", lambda device_id: ("phone", device_id))

    def owned_by(owner):
        if owner is not None:
            with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
                session_store(db).sessions.patch_model_config(target["session_id"], {"client_scope": owner})
        return target

    return owned_by


def _context(account, emit=None, connection="console"):
    if account is None:
        return RpcContext(caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key=connection, transport="socket"),
                          emit=emit, connection_key=connection)
    return RpcContext(caller=RpcCaller(kind=CALLER_DEVICE, device_id=account, device_tier="console",
                                       connection_key=account, transport="gateway"), emit=emit, connection_key=account)


def _result(account, method, emit=None, **params):
    connection = "desktop" if account is None and "client_scope" in params else "console"
    frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                     _context(account, emit, connection))
    assert "error" not in frame, frame
    return frame["result"]


def _channel(account, **signed_in):
    """The agent's channel as *account* reads it (``None``: this computer's console, signed in as ``client_scope``
    or as none): its list row and its detail."""

    (row,) = _result(account, "runtime.operator.channel.list", **signed_in)["channels"]
    return row, _result(account, "runtime.operator.channel.get", channel_id=row["channel_id"], **signed_in)["channel"]


def test_another_accounts_chat_never_rides_the_agents_channel(agent):
    """MUTATION (``listing._as_read_by``): return the roster unchanged and the other account reads the chat's id,
    its title and its trace through the channel."""

    target = agent(OWNER)
    listed, detail = _channel(OTHER)
    text = json.dumps([listed, detail], default=str)
    # Nothing of the chat: not its id (the channel id is the agent's), its title or text, its trace or deliveries.
    assert target["session_id"] not in text and "Amelia message" not in text, text
    assert detail["channel_id"] == "builder::personainst_builder" and detail["session_id"] is None
    assert detail["trace"] is None and detail["history"] is None and "dispatch_deliveries" not in detail
    assert detail["display_name"] == "Amelia"


@pytest.mark.parametrize("owner,reader", [(OWNER, OWNER), (None, OTHER)], ids=["own", "untagged"])
def test_its_own_and_an_untagged_chat_still_ride_the_channel(agent, owner, reader):
    """MUTATION (``listing._as_read_by``): drop every bound chat for an account and these channels lose theirs."""

    target = agent(owner)
    listed, detail = _channel(reader)
    assert listed["session_id"] == detail["session_id"] == target["session_id"]
    assert detail["conversation"]["title"] == "Amelia message 0"
    assert [entry["tool_name"] for entry in detail["trace"]["entries"]] == ["terminal"]
    assert detail["history"]["session_id"] == target["session_id"] and detail["dispatch_deliveries"] == []


def test_the_consoles_channel_is_unchanged(agent):
    """This install's own console names no account and reads every chat, as the frame's channel does."""

    target = agent(OWNER)
    listed, detail = _channel(None)
    # The detail answers the frame's row as the wire spells it (``to_jsonable``).
    assert detail == to_jsonable(read_operator_channel(listed["channel_id"]))
    assert detail["session_id"] == target["session_id"] and detail["trace"]["entries"]


def test_the_signed_in_desktop_carries_only_its_accounts_chat(agent):
    """This computer's console is the operator by its connection, yet a chat answers by the account it names
    (revision 24).

    MUTATION (``workspace_reads._chat_reader``): key the chats on the operator's connection and the desktop signed in
    as the other account reads the chat.
    MUTATION (``ArtifactReader.admits``): admit the operator's connection and its reader admits the other's chat."""

    target = agent(OWNER)
    listed, detail = _channel(None, client_scope=OTHER)
    assert target["session_id"] not in json.dumps([listed, detail], default=str)
    assert detail["channel_id"] == "builder::personainst_builder" and detail["history"] is None
    listed, detail = _channel(None, client_scope=OWNER)
    assert detail["session_id"] == target["session_id"] and detail["trace"]["entries"]
    desktop = {scope: artifact_reader({"client_scope": scope}, _context(None)) for scope in (OWNER, OTHER)}
    assert [desktop[scope].admits(target["session_id"]) for scope in (OWNER, OTHER)] == [True, False]


def test_a_delivery_is_pushed_only_to_an_account_that_reads_its_chat(agent):
    """MUTATION (``workspace_reads._delivery_emit``): drop the chat owner arm and the other account hears a delivery
    into a chat that is not its own.
    MUTATION (``workspace_reads._delivery_emit``): pass every delivery to the operator's connection and the desktop
    signed in as the other account hears it."""

    from agent_runtime.running_work import DISPATCH_DELIVERY_SUBSCRIPTIONS, DISPATCH_DELIVERY_WATCH_KEY

    target = agent(OWNER)
    readers = {"owner": (OWNER, {}), "other": (OTHER, {}), "console": (None, {}),
               "desktop as other": (None, {"client_scope": OTHER})}
    heard = {key: [] for key in readers}
    for key, (account, signed_in) in readers.items():
        assert _result(account, "runtime.operator.channel.deliveries.subscribe", emit=heard[key].append,
                       **signed_in)["subscribed"]
    try:
        DISPATCH_DELIVERY_SUBSCRIPTIONS.publish(DISPATCH_DELIVERY_WATCH_KEY, {
            "session_id": target["session_id"], "persona_instance_id": target["persona_instance_id"],
            "dispatch_id": "d1"})
    finally:
        for account, signed_in in readers.values():
            _result(account, "runtime.operator.channel.deliveries.subscribe", watch=False, **signed_in)
    assert {key: [f["params"]["dispatch_id"] for f in sink] for key, sink in heard.items()} == {
        "owner": ["d1"], "other": [], "console": ["d1"], "desktop as other": []}
