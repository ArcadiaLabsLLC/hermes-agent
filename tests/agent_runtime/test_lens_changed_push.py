"""A connected Eternia hears the Lens move by push, and re-reads ``runtime.lens.fold`` without the frame.

Row RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME. A real serve socket subscribes with
``runtime.lens.subscribe``; a monitor written through the real ``runtime.lens.create`` sends one
``runtime.lens.changed`` notice carrying the store revision; a bare observation write sends none.

Row RT-PKG-THE-LENS-PUSH-ALSO-FIRES-WHEN-A-FEED-READING-LANDS-OR-A-SHARED-RECIPE-CHANGES: a poll pass that
writes a reading sends one ``reading`` notice for its monitor, and a recipe shared through the real
``runtime.lens.recipe.share`` sends one ``recipe`` notice naming no monitor.
"""
from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.lens.poller import LensPoller
from agent_runtime.lens.store import LensStore
from agent_runtime.serve import LENS_CHANGED_METHOD
from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

pytestmark = [pytest.mark.timeout(120), pytest.mark.usefixtures("public_dns")]

T0 = datetime(2026, 11, 15, 12, tzinfo=UTC)


def _manifest() -> dict:
    return {"version": 1, "monitor_id": "status",
            "feeds": [{"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000,
                       "source": {"url": "https://status.example.invalid/health", "selector": "$.cpu"}}],
            "rules": [], "automation": {"level": "notify", "when": "urgent", "daily_turn_cap": 0},
            "persona_id": None}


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


def _subscribed(watcher) -> None:
    watcher.send({"jsonrpc": "2.0", "id": "sub", "method": "runtime.lens.subscribe", "params": {}})
    assert _read_rpc(watcher, "sub")["result"]["subscribed"] is True


def _call(connection, rid: str, method: str, params: dict) -> dict:
    connection.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    reply = _read_rpc(connection, rid)
    assert "result" in reply, reply
    return reply["result"]


def test_a_poll_pass_that_writes_a_reading_pushes_one_reading_notice(isolate_agent_runtime_root, monkeypatch):
    """KILLING MUTATION (seen red): ``poller._announce_readings`` returning before it announces -> nothing heard."""
    monkeypatch.setattr("agent_runtime.lens.start_lens_poller", lambda **_: None)  # the serve's own would read it first
    poller = LensPoller(clock=lambda: T0,
                        client=httpx.Client(transport=httpx.MockTransport(
                            lambda request: httpx.Response(200, json={"cpu": 42}))))
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="operator") as (operator, _):
        _call(operator, "make", "runtime.lens.create", {"manifest": _manifest()})
        _call(operator, "seal", "runtime.lens.seal", {"monitor_id": "status"})
        _call(operator, "on", "runtime.lens.enable", {"monitor_id": "status"})
        _subscribed(watcher)

        assert poller.tick() == 1
        read_at = LensStore().store_revision()
        heard = _heard(watcher, "after")
        assert poller.tick() == 0  # nothing due: no reading, no notice
        heard_idle = _heard(watcher, "idle")

    assert heard == [{"store_revision": read_at, "kind": "reading", "monitor_id": "status"}]
    assert LensStore().latest("status", "api")["value"] == 42
    assert heard_idle == []


def test_a_shared_recipe_pushes_one_recipe_notice(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): ``recipe_shelf._push_recipe_change`` returning before it pushes -> nothing heard."""
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="operator") as (operator, _):
        _call(operator, "make", "runtime.lens.create", {"manifest": _manifest(), "workspace_id": "ws_team"})
        _call(operator, "seal", "runtime.lens.seal", {"monitor_id": "status"})
        _subscribed(watcher)

        _call(operator, "share", "runtime.lens.recipe.share", {"monitor_id": "status"})
        shared_at = LensStore().store_revision()
        heard = _heard(watcher, "after")

    assert heard == [{"store_revision": shared_at, "kind": "recipe", "monitor_id": None}]


@pytest.mark.parametrize("verb,kind", [
    ("proposal.answer", "action"), ("undo", "action"), ("ingress.register", "ingress"),
    ("ingress.revoke", "ingress"), ("ingress.bind", "ingress"),
])
def test_standalone_write_reaches_a_second_subscriber(isolate_agent_runtime_root, tmp_path, verb, kind):
    from agent_runtime.lens.store_actions import record_action, set_after_digest, wall_ms
    from agent_runtime.lens.undo import BeforeImage, file_digest, keep_image

    store = LensStore()
    manifest = _manifest()
    manifest["feeds"][0].update(kind="push", source={})
    store.create(manifest)
    store.seal("status")
    route = {"monitor_id": "status", "kind": "alertmanager"}
    with running_serve() as handle, client(handle, name="watcher") as (watcher, _), \
            client(handle, name="writer") as (writer, _):
        if verb in ("proposal.answer", "undo"):
            row = record_action(store, episode_id="episode", monitor_id="status", turn_id="turn",
                                tool="write_file", arguments={}, verdict=None, decided_by="owner",
                                result="proposed" if verb == "proposal.answer" else "ran",
                                why=None, undoable=verb == "undo", created_ms=wall_ms())
            params = {"action_id": row["action_id"]}
            if verb == "undo":
                note = tmp_path / "note"
                note.write_bytes(b"after")
                keep_image(store, row["action_id"], BeforeImage(str(note), True, b"before"))
                set_after_digest(store, row["action_id"], file_digest(note))
            else:
                params["decision"] = "deny"
        elif verb == "ingress.revoke":
            added = _call(writer, "seed", "runtime.lens.ingress.register", route)
            params = {"route_id": added["route_id"]}
        elif verb == "ingress.bind":
            params = {"host": "127.0.0.1", "port": 41234}
        else:
            params = route
        _subscribed(watcher)
        before = store.store_revision()
        _call(writer, "write", "runtime.lens." + verb, params)
        after = store.store_revision()
        heard = _heard(watcher, "sync")
    assert heard == [{"store_revision": after, "kind": kind,
                      "monitor_id": None if verb == "ingress.bind" else "status"}]
    assert after > before
