"""A connected Eternia hears an operator channel's deliveries change by push, without the frame.

Row RT-PKG-ETERNIA-HEARS-WHEN-AN-OPERATOR-CHANNELS-DELIVERIES-CHANGE-WITHOUT-THE-FRAME. A chat's
``dispatch_deliveries`` are its rows' delivery markers, and every such row is written by a turn
``forge_delivery_turn`` runs; so a real serve socket that subscribed with
``runtime.operator.channel.deliveries.subscribe`` hears one ``...deliveries.changed`` per forged delivery,
whether the turn succeeded or failed. The chat turn itself is faked at the mission-chat door.
"""
from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.running_work import forge
from agent_runtime.running_work import DISPATCH_DELIVERIES_CHANGED_METHOD
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = pytest.mark.timeout(120)

SUBSCRIBE = "runtime.operator.channel.deliveries.subscribe"


def _heard(connection, rid: str) -> list[dict]:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.realm.list", "params": {}})
    frames = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == DISPATCH_DELIVERIES_CHANGED_METHOD:
            frames.append(frame["params"])
    return frames


def _forge(dispatch_id: str) -> bool:
    ok, _payload = forge.forge_delivery_turn(
        root_session_id="chat_sender_1", persona_id="dev", persona_instance_id="personainst_dev_1",
        message="delivered", client_message_id=f"cm-{dispatch_id}", dispatch_id=dispatch_id)
    return ok


def test_a_forged_delivery_pushes_one_notice_to_a_watcher(isolate_agent_runtime_root, monkeypatch):
    """KILLING MUTATION (seen red): ``announce_delivery`` returning 0 before it publishes -> nothing heard."""
    answers = iter([(0, {"ok": True}), (1, {"ok": False})])
    monkeypatch.setattr(forge, "run_mission_chat_turn", lambda _args, *, request: next(answers))
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="bystander") as (bystander, _):
        watcher.send({"jsonrpc": "2.0", "id": "sub", "method": SUBSCRIBE, "params": {}})
        assert _read_rpc(watcher, "sub")["result"] == {"subscribed": True}

        assert _forge("dispatch_a") is True
        assert _forge("dispatch_b") is False  # a failed turn may still have written its row
        heard = _heard(watcher, "after")
        heard_by_bystander = _heard(bystander, "after2")

        watcher.send({"jsonrpc": "2.0", "id": "stop", "method": SUBSCRIBE, "params": {"watch": False}})
        assert _read_rpc(watcher, "stop")["result"] == {"subscribed": False}
        monkeypatch.setattr(forge, "run_mission_chat_turn", lambda _args, *, request: (0, {"ok": True}))
        _forge("dispatch_c")
        heard_after_stop = _heard(watcher, "after3")

    assert heard == [
        {"session_id": "chat_sender_1", "persona_instance_id": "personainst_dev_1", "dispatch_id": "dispatch_a"},
        {"session_id": "chat_sender_1", "persona_instance_id": "personainst_dev_1", "dispatch_id": "dispatch_b"},
    ]
    assert heard_by_bystander == []
    assert heard_after_stop == []


@pytest.mark.parametrize("params,reason", [({}, "no_push_channel"), ({"watch": "yes"}, "invalid_params"),
                                           ({"channel_id": "c"}, "invalid_params")])
def test_a_bad_or_unpushable_subscribe_is_refused(isolate_agent_runtime_root, params, reason):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": SUBSCRIBE, "params": params})
    assert reply["error"]["data"]["reason"] == reason
