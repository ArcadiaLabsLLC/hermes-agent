"""The owning serve, real console RPC, pinned TLS and a second authenticated device."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from socket import socket
from threading import Event
from types import SimpleNamespace

import pytest

from agent_runtime.devices import listener_endpoint, read_certificate
from agent_runtime.serve import ServeSocketServer, read_socket_owner
from agent_runtime.peer_calls import serve_gateway_credentials
from agent_runtime.serve.lifecycle.gateway_listener import publication, reconciler
from tests.agent_runtime.test_serve_gateway_lane import (
    _frames_until, _rpc, _store_root, device_client, loopback_client, pair_device, running_serve,
)
from tests.waiting import wait_until

LOCAL = "127.0.0.1"
PREFIX = "runtime.gateway.listen."


@contextmanager
def _held():
    with socket() as holder:
        holder.bind((LOCAL, 0))
        holder.listen()
        yield holder.getsockname()[1]


def _free():
    with _held() as port:
        return port


def _ask(console, verb, **params):
    reply = _rpc(console, PREFIX + verb, params)
    assert "result" in reply, reply
    return reply["result"]


def _get(console):
    """The listener as a client that subscribes now reads it, on a connection of its own."""

    with loopback_client(SimpleNamespace(port=console._port)) as fresh:
        snapshot = _ask(fresh, "subscribe")
    assert snapshot.pop("subscribed") is True
    return snapshot


def _set(console, listen=LOCAL, **params):
    return _ask(console, "set", listen=listen, **params)


def _door(snapshot):
    facts = snapshot["effective"]
    assert facts["state"] == "listening", snapshot
    return SimpleNamespace(gateway_port=facts["port"], fingerprint=facts["cert_fingerprint"])


def _verify(snapshot, credential):
    facts = snapshot["effective"]
    with device_client(_door(snapshot), credential) as (client, hello):
        assert hello["event"] == "hello_ok"
        assert hello["gateway"]["outcome"] == "listening"
        for key in ("host", "port", "started_at", "cert_fingerprint"):
            assert hello["gateway"][key] == facts[key]
        client.send({"op": "ping"})
        assert client.read_frame()["event"] == "busy"


def _closed(port):
    with socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex((LOCAL, port)) != 0


@pytest.fixture
def servers(monkeypatch):
    started = []
    original = ServeSocketServer.start_accepting

    def track(server):
        if server._on_accept_exit:
            started.append(server)
        original(server)

    monkeypatch.setattr(ServeSocketServer, "start_accepting", track)
    return started


def test_live_enable_replace_disable_and_resume():
    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        assert _get(console)["effective"]["state"] == "disabled"
        first = _set(console)
        assert first["changed"] and first["reconciliation"] == {"status": "applied", "reason": None}
        _verify(first, credential)
        port = _free()
        moved = _set(console, port=port)
        assert moved["effective"]["port"] == port
        _closed(first["effective"]["port"])
        _verify(moved, credential)
        off = _set(console, False)
        assert off["desired"] == {"listen": False, "port": port}
        assert off["effective"]["state"] == "disabled"
        assert listener_endpoint(read_socket_owner(_store_root()))["host"] is None
        _closed(port)
        resumed = _set(console)
        assert resumed["effective"]["port"] == port
        _verify(resumed, credential)


def test_busy_port_keeps_permitted_listener_and_unchanged_retry():
    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        first = _set(console)
        with _held() as busy:
            failed = _set(console, port=busy)
            assert failed["reconciliation"] == {"status": "failed", "reason": "address_in_use"}
            assert failed["effective"] == first["effective"]
            _verify(failed, credential)
        assert _get(console)["revision"] == failed["revision"]
        again = _set(console, port=busy)
        assert again["changed"] is False
        assert again["effective"]["port"] == busy
        _verify(again, credential)


def test_restrictive_change_withdraws_before_preparing(monkeypatch):
    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        before = _set(console, "0.0.0.0")
        _verify(before, credential)
        seen = []

        def check(*args, **kwargs):
            seen.append(listener_endpoint(read_socket_owner(_store_root())))
            raise ValueError("cannot load certificate")

        monkeypatch.setattr(reconciler, "verified_gateway_tls", check)
        failed = _set(console)
        assert seen[0]["host"] is None
        assert failed["reconciliation"]["reason"] == "certificate_unavailable"
        assert failed["effective"]["state"] == "unavailable"
        _closed(before["effective"]["port"])


def test_certificate_mismatch_never_publishes(monkeypatch):
    from dataclasses import replace
    from agent_runtime.devices import gateway_tls

    with running_serve() as handle, loopback_client(handle) as console:
        original = gateway_tls.ensure_certificate
        monkeypatch.setattr(gateway_tls, "ensure_certificate",
                            lambda *a, **kw: replace(original(*a, **kw), fingerprint="f" * 64))
        result = _set(console)
        assert result["reconciliation"]["reason"] == "certificate_unavailable"
        assert result["effective"]["port"] is None
        assert listener_endpoint(read_socket_owner(_store_root()))["host"] is None


def test_accept_failure_preserves_owner_loopback_and_an_active_run(monkeypatch):
    entered, finish = Event(), Event()

    def dispatch(argv):
        entered.set()
        return 0 if finish.wait(8) else 1

    with running_serve(dispatch=dispatch) as handle, loopback_client(handle) as console, loopback_client(handle) as turn:
        turn.send({"id": "turn", "argv": ["harness", "characters", "rows", "--draft", "d1"]})
        try:
            assert entered.wait(5)
            with monkeypatch.context() as patch:
                patch.setattr(ServeSocketServer, "await_accepting", lambda self, timeout: False)
                failed = _set(console)
                assert failed["reconciliation"]["reason"] == "accept_start_failed"
                assert failed["effective"]["port"] is None
                assert read_socket_owner(_store_root())["port"] == handle.port
            with loopback_client(handle) as other:
                _verify(_set(other), pair_device())
        finally:
            finish.set()
        assert _frames_until(turn, "exit")[-1]["code"] == 0


def test_unexpected_exit_invalidates_and_reopens(servers):
    with running_serve() as handle, loopback_client(handle) as console, loopback_client(handle) as observer:
        before = _set(console)
        _ask(observer, "subscribe")
        servers[0]._close_listener()
        wait_until(lambda: len(servers) == 2, timeout=4)
        invalidated = observer.read_frame()["params"]
        assert invalidated["reconciliation"]["reason"] == "accept_loop_exited"
        assert invalidated["effective"]["port"] is None
        live = observer.read_frame()["params"]
        assert live["revision"] > invalidated["revision"] > before["revision"]
        assert _get(console) == live
        _verify(live, pair_device())


def test_recovery_budget_survives_flapping_until_explicit_retry(servers, monkeypatch):
    monkeypatch.setattr(reconciler, "_RECOVERY_DELAYS", (0.01, 0.02))
    with running_serve() as handle, loopback_client(handle) as console:
        _set(console)
        for index in range(3):
            wait_until(lambda: len(servers) > index and servers[index].admission_open, timeout=3)
            servers[index]._close_listener()
        wait_until(lambda: _get(console)["reconciliation"]["reason"] == "recovery_exhausted", timeout=2)
        assert len(servers) == 3
        _verify(_set(console), pair_device())


def test_newer_disable_fences_a_ready_candidate(monkeypatch, servers):
    entered, release = Event(), Event()
    start = ServeSocketServer.await_accepting

    def wait(server, timeout):
        assert start(server, timeout)
        entered.set()
        return release.wait(6)

    monkeypatch.setattr(ServeSocketServer, "await_accepting", wait)
    with running_serve() as handle, loopback_client(handle) as first, loopback_client(handle) as second:
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(_rpc, first, PREFIX + "set", {"listen": LOCAL})
            try:
                assert entered.wait(4)
                assert _get(second)["reconciliation"]["status"] == "pending"
                assert not servers[0].admission_open
                assert _set(second, False)["effective"]["state"] == "disabled"
            finally:
                release.set()
            assert future.result()["error"]["data"]["reason"] == "superseded"
            assert _get(second)["effective"]["state"] == "disabled"
            _closed(servers[0].port)


def test_subscribe_orders_baseline_before_changes_and_reconnect(monkeypatch):
    armed, entered, release = Event(), Event(), Event()
    send = publication._Outbox.offer

    def delay(outbox, send_frame, item):
        if armed.is_set() and isinstance(item, tuple) and item[0]:
            entered.set()
            assert release.wait(6)
        return send(outbox, send_frame, item)

    monkeypatch.setattr(publication._Outbox, "offer", delay)
    with running_serve() as handle, loopback_client(handle) as console, loopback_client(handle) as observer:
        baseline = _get(console)
        armed.set()
        observer.send({"jsonrpc": "2.0", "method": PREFIX + "subscribe", "params": {}, "id": 1})
        assert entered.wait(4)
        console.send({"jsonrpc": "2.0", "method": PREFIX + "set", "params": {"listen": LOCAL}, "id": 2})
        release.set()
        reply = observer.read_frame()
        assert reply.get("id") == 1 and reply["result"] == {**baseline, "subscribed": True}
        result = console.read_frame()["result"]
        for revision in range(baseline["revision"] + 1, result["revision"] + 1):
            push = observer.read_frame()
            assert push["method"] == PREFIX + "changed"
            assert push["params"]["revision"] == revision
        with loopback_client(handle) as fresh:
            assert _ask(fresh, "subscribe") == {**_get(console), "subscribed": True}


def test_restart_reloads_desired_state_and_replaces_boot():
    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        first = _set(console, port=_free())
    with running_serve() as handle, loopback_client(handle) as console:
        second = _get(console)
        assert second["desired"] == first["desired"]
        assert second["install_id"] == first["install_id"]
        assert second["boot_id"] != first["boot_id"]
        assert second["boot_id"] == handle.ready["boot_id"]
        _verify(second, credential)


def test_drain_fences_inflight_bind(monkeypatch, servers):
    entered, release, done = Event(), Event(), Event()
    apply = reconciler.GatewayListener._apply

    def completed(*args, **kwargs):
        try:
            return apply(*args, **kwargs)
        finally:
            done.set()

    monkeypatch.setattr(reconciler.GatewayListener, "_apply", completed)
    build = reconciler.verified_gateway_tls

    def delayed(*args, **kwargs):
        context = build(*args, **kwargs)
        entered.set()
        assert release.wait(8)
        return context

    monkeypatch.setattr(reconciler, "verified_gateway_tls", delayed)
    with running_serve() as handle, loopback_client(handle) as writer, loopback_client(handle) as drainer:
        writer.send({"jsonrpc": "2.0", "id": 1, "method": PREFIX + "set", "params": {"listen": LOCAL}})
        try:
            assert entered.wait(4)
            drainer.send({"op": "drain", "force": True})
            _frames_until(drainer, "draining")
        finally:
            release.set()
    assert done.wait(5)
    assert not servers
    assert not read_socket_owner(_store_root()).get("gateway")


def test_only_owner_may_apply_and_unconfirmed_access_fails_closed(monkeypatch):
    from hermes_cli import config

    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        live = _set(console)
        with device_client(_door(live), credential) as (remote, hello):
            assert hello["event"] == "hello_ok"
            for verb in ("subscribe", "set"):
                answer = _rpc(remote, PREFIX + verb, {"listen": False} if verb == "set" else {})
                assert "error" in answer, answer
            assert _get(console)["revision"] == live["revision"]
            with monkeypatch.context() as patch:
                patch.setattr(config, "is_managed", lambda: True)
                denied = _rpc(console, "runtime.gateway.access.set", {"allow": False})
                assert denied["error"]["data"]["reason"] == "config_managed"
            _closed(live["effective"]["port"])
            assert _get(console)["effective"]["state"] == "unavailable"
        assert _rpc(console, "runtime.gateway.access.set", {"allow": False})["result"]["access"] is False
        restored = _get(console)
        with device_client(_door(restored), credential) as (remote, hello):
            assert hello["event"] == "hello_ok"
            answer = _rpc(console, "runtime.gateway.access.set", {"allow": True})["result"]
            assert answer["closed"] == 1
        assert _get(console)["effective"] == restored["effective"]


def test_discovery_identity_and_peer_withdrawal_share_one_generation(monkeypatch, tmp_path):
    from agent_runtime.devices.gateway_peers import apply_peer_announce, read_peer_cache

    sent = []

    def capture(root, payload):
        apply_peer_announce(tmp_path, "peer", payload)
        sent.append(payload)

    monkeypatch.setattr(publication, "announce_to_peers", capture)
    with running_serve() as handle, loopback_client(handle) as console:
        first = _set(console)
        pin = read_certificate(_store_root()).fingerprint
        with _held() as busy:
            failed = _set(console, port=busy)
            row = _rpc(console, "runtime.gateway.id")["result"]
            assert row["listener"] == listener_endpoint(read_socket_owner(_store_root()))
            assert row["revision"] == failed["revision"]
            assert row["boot_id"] == first["boot_id"]
            assert row["cert_fingerprint"] == pin
            assert row["endpoints"] == [{"host": LOCAL, "port": first["effective"]["port"]}]
            wait_until(lambda: sent and sent[-1]["endpoints"] == row["endpoints"])
            assert sent[-1]["cert_fingerprint"] == pin
            assert read_peer_cache(tmp_path)["peer"].endpoints
        _set(console, False)
        wait_until(lambda: sent[-1]["endpoints"] == [])
        cached = read_peer_cache(tmp_path)["peer"]
        assert not cached.endpoints and not cached.cert_fingerprint
        assert _rpc(console, "runtime.gateway.id")["result"]["endpoints"] == []


def test_late_authenticated_device_cannot_enter_retired_server(monkeypatch, servers):
    entered, release = Event(), Event()
    original = serve_gateway_credentials.authenticate_hello

    def delayed(*args, **kwargs):
        decision = original(*args, **kwargs)
        entered.set()
        assert release.wait(6)
        return decision

    monkeypatch.setattr(serve_gateway_credentials, "authenticate_hello", delayed)
    credential = pair_device()
    with running_serve() as handle, loopback_client(handle) as console:
        live = _set(console)

        def connect():
            with device_client(_door(live), credential) as (_, hello):
                return hello

        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(connect)
            try:
                assert entered.wait(4)
                _set(console, False)
            finally:
                release.set()
            assert not future.result()
            assert not servers[0].connections()
            assert servers[0]._accepted == 0


def test_nonowner_stdio_cannot_save():
    from agent_runtime.devices import gateway_listen_config
    from agent_runtime.serve_process import serve_loop
    import io
    import json

    request = {"jsonrpc": "2.0", "id": 1, "method": PREFIX + "set", "params": {"listen": LOCAL}}
    output = io.StringIO()
    serve_loop(io.StringIO(json.dumps(request) + "\n"), output, socket_lane=False)
    frames = [json.loads(line) for line in output.getvalue().splitlines()]
    answer = next(frame for frame in frames if frame.get("id") == 1)
    assert answer["error"]["data"]["reason"] == "socket_unavailable"
    assert gateway_listen_config() == (None, 0)


def test_access_write_during_tls_start_preserves_both_settings(monkeypatch):
    from agent_runtime.devices import gateway_access_allowed, gateway_listen_config

    entered, release = Event(), Event()
    build = reconciler.verified_gateway_tls

    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(8)
        return build(*args, **kwargs)

    monkeypatch.setattr(reconciler, "verified_gateway_tls", delayed)
    with running_serve() as handle, loopback_client(handle) as writer, loopback_client(handle) as other:
        with ThreadPoolExecutor(1) as pool:
            port = _free()
            work = pool.submit(_set, writer, port=port)
            try:
                assert entered.wait(5)
                result = _rpc(other, "runtime.gateway.access.set", {"allow": False})
                assert result["result"]["access"] is False
            finally:
                release.set()
            live = work.result()
        assert gateway_listen_config() == (LOCAL, port)
        assert not gateway_access_allowed()
        with device_client(_door(live), pair_device()) as (_, hello):
            assert hello["access"] is False


def test_repeated_subscribe_keeps_both_rpc_replies():
    with running_serve() as handle, loopback_client(handle) as client:
        for rid in (1, 2):
            client.send({"jsonrpc": "2.0", "method": PREFIX + "subscribe", "params": {}, "id": rid})
        first, second = client.read_frame(), client.read_frame()
        assert [first["id"], second["id"]] == [1, 2]
        assert first["result"] == second["result"]


def test_gateway_accept_thread_start_failure_keeps_the_boot(monkeypatch):
    from agent_runtime.devices import set_gateway_listen

    port = _free()
    set_gateway_listen(listen=LOCAL, port=port)
    original = ServeSocketServer.start_accepting

    def fail_gateway(server):
        if server._on_accept_exit:
            raise RuntimeError("thread unavailable")
        original(server)

    monkeypatch.setattr(ServeSocketServer, "start_accepting", fail_gateway)
    with running_serve() as handle, loopback_client(handle) as console:
        assert handle.ready["gateway"]["outcome"] == "error:accept_start_failed"
        assert _get(console)["reconciliation"]["reason"] == "accept_start_failed"
        _closed(port)
        monkeypatch.setattr(ServeSocketServer, "start_accepting", original)
        _verify(_set(console), pair_device())
