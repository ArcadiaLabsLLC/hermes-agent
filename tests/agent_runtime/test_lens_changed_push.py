"""A connected Eternia hears the Lens move by push, and re-reads ``runtime.lens.fold`` without the frame.

Row RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME. A real serve socket subscribes with
``runtime.lens.subscribe``; a monitor written through the real ``runtime.lens.create`` sends one
``runtime.lens.changed`` notice carrying the store revision; a poll-only observation sends none.
"""
from __future__ import annotations

import pytest

from agent_runtime import serve_rpc
from agent_runtime.lens.store import LensStore
from agent_runtime.serve_workspace_subscriptions import LENS_CHANGED_METHOD
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve
from tests.agent_runtime.test_stream_heartbeat_lens_revision import T0, _manifest

pytestmark = pytest.mark.timeout(120)


def _heard(connection, rid: str) -> list[dict]:
    """Every ``runtime.lens.changed`` frame the connection carries before the reply to round trip ``rid``."""
    connection.send({"jsonrpc": "2.0", "id": rid, "method": "runtime.lens.list", "params": {}})
    frames = []
    while (frame := connection.read_frame()) is not None and frame.get("id") != rid:
        if frame.get("method") == LENS_CHANGED_METHOD:
            frames.append(frame["params"])
    return frames


def test_a_lens_write_pushes_one_notice_to_a_subscriber(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): ``publish_lens_change`` returning 0 before it publishes -> nothing heard."""
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="bystander") as (bystander, _):
        watcher.send({"jsonrpc": "2.0", "id": "sub", "method": "runtime.lens.subscribe", "params": {}})
        assert _read_rpc(watcher, "sub")["result"]["subscribed"] is True

        bystander.send({"jsonrpc": "2.0", "id": "make", "method": "runtime.lens.create",
                        "params": {"manifest": _manifest()}})
        _read_rpc(bystander, "make")
        created = LensStore().store_revision()
        LensStore().record("status", "api", observed_at=T0, received_at=T0, value=1.0, reason="ok")
        heard = _heard(watcher, "after")
        heard_by_bystander = _heard(bystander, "after2")

        watcher.send({"jsonrpc": "2.0", "id": "stop", "method": "runtime.lens.subscribe",
                      "params": {"watch": False}})
        assert _read_rpc(watcher, "stop")["result"]["subscribed"] is False
        bystander.send({"jsonrpc": "2.0", "id": "drop", "method": "runtime.lens.retire",
                        "params": {"monitor_id": "status"}})
        _read_rpc(bystander, "drop")
        heard_after_stop = _heard(watcher, "after3")

    assert heard == [{"store_revision": created, "kind": "monitor", "monitor_id": "status"}]
    assert heard_by_bystander == []
    assert heard_after_stop == []


@pytest.mark.parametrize("params,reason", [({}, "no_push_channel"), ({"watch": "yes"}, "invalid_params"),
                                           ({"workspace_id": "w"}, "invalid_params")])
def test_a_bad_or_unpushable_subscribe_is_refused(isolate_agent_runtime_root, params, reason):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.lens.subscribe",
                                      "params": params})
    assert reply["error"]["data"]["reason"] == reason
