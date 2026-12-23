"""RT-PETS-PAIRING-GATEWAY-ID-AND-UNPAIR-HAVE-THEIR-OWN-CALLS-ON-THE-RUNNING-HERMES: the gateway verbs' typed calls.

``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` / ``.peers.revoke`` / ``.devices.list`` each call one verb
on the ``devices`` door, the body the harness CLI prints, so the claims here are: the method answers the envelope the
verb prints (one body, two doors), a refusal is the verb's own word on ``error.data``, the typed params reach the
verb as its flags, and only this install's own console may call any of the five (review w1118a.77).

Killing mutations, each seen red:

* answer ``err`` for every ``GatewayVerbRefused`` as ``reason = code`` in ``gateway_actions._verb_reply`` -> the
  unknown-peer revoke says ``not_found``, ``test_revoking_an_install_nobody_paired_is_not_found`` red;
* drop ``"not_found"`` from ``gateway_actions._ERROR_CODES`` -> the unknown-peer revoke answers 4090,
  ``test_revoking_an_install_nobody_paired_is_not_found`` red;
* drop ``flags["port"] = port`` in ``_runtime_gateway_peers_join`` -> the verb never sees the port,
  ``test_join_hands_the_verb_its_flags`` red;
* drop ``"runtime.gateway.peers.revoke"`` (or ``"runtime.gateway.devices.list"``) from ``LOCAL_CONSOLE_METHODS`` ->
  a console-tier device may unpair (or read the paired-device list), ``test_only_this_installs_console_may_call_them``
  red.
"""

from __future__ import annotations

from agent_runtime.devices.hello_address import hello_fields, install_address

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import gateway_attach
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.serve_methods import LOCAL_CONSOLE_METHODS, authorize_call
from agent_runtime.vocabulary import LOCAL_CONSOLE, STDIO_OWNER, TIER_CONSOLE, TIER_READ, RpcCaller
from agent_runtime.devices.gateway_endpoints import candidates as endpoint_candidates
from agent_runtime.serve_methods.serve_rpc import method_tier
from tests._downstream.load_wait import wait_for

PEER = "inst_aaaaaaaaaaaa"
METHODS = (
    "runtime.gateway.id",
    "runtime.gateway.introduce",
    "runtime.gateway.peers.join",
    "runtime.gateway.peers.revoke",
    "runtime.gateway.devices.list",
    "runtime.gateway.devices.remove",
    "runtime.gateway.attach",
)


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    """The runtime root inside this test's tmp dir: these methods mint and revoke credentials."""

    root = tmp_path / "agent-runtime"
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root))
    resolved = roots.store_root().resolve()
    assert resolved == root.resolve() or root.resolve() in resolved.parents
    return roots.store_root()


@pytest.fixture(autouse=True)
def gateway_configured(monkeypatch):
    from agent_runtime.serve_process import gateway_listener

    for home in (gateway_listener, endpoint_candidates):
        monkeypatch.setattr(home, "gateway_listen_config", lambda: ("10.0.0.4", 8765))


def _rpc(method: str, **params) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "g", "method": method, "params": params},
                                    serve_rpc.RpcContext(caller=STDIO_OWNER))


def _cli(capsys, *argv: str) -> dict:
    from hermes_cli.harness_parts import parser as harness_tree

    parser = argparse.ArgumentParser(prog="hermes")
    harness_tree.build_parser(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["harness", "gateway", *argv, "--json"])
    args.func(args)
    out = capsys.readouterr().out
    return json.loads(out[out.find("{"):])


def _without_volatile(envelope: dict) -> dict:
    return {key: value for key, value in envelope.items() if key not in {"generated_at", "error_id"}}


def test_gateway_id_answers_the_verbs_own_envelope(root, capsys):
    from agent_runtime.install_roots import ensure_install_identity

    ensure_install_identity(root)
    reply = _rpc("runtime.gateway.id")
    assert "error" not in reply, reply
    result = reply["result"]
    assert result["kind"] == "gateway_install"
    assert _without_volatile(result) == _without_volatile(_cli(capsys, "id"))
    assert capsys.readouterr().out == "", "the typed door printed to stdout"


def test_gateway_id_with_no_identity_is_the_verbs_not_found(root):
    reply = _rpc("runtime.gateway.id")
    assert reply["error"]["code"] == serve_rpc.ERR_NOT_FOUND
    assert reply["error"]["data"]["code"] == "not_found"
    assert not (root / "gateway" / "install.json").exists(), "a read must never mint"


def test_introduce_mints_both_halves_through_the_verb(root):
    reply = _rpc("runtime.gateway.introduce", for_install="inst_bbbbbbbbbbbb", for_device="dev_1", client_scope="d" * 64,
                 correlation="grant_1")
    result = reply["result"]
    assert result["kind"] == "gateway_introduction"
    assert result["correlation"] == "grant_1"
    assert result["for_install_id"] == "inst_bbbbbbbbbbbb" and result["for_device_id"] == "dev_1"
    assert len(result["peer"]["peer_code"]) == 8 and len(result["device"]["code"]) == 8
    assert json.loads(result["peer"]["join_payload"])["peer_code"] == result["peer"]["peer_code"]
    assert result["grant_payload"]["peer_join_payload"] == result["peer"]["join_payload"]


def test_introduce_with_nobody_to_scope_to_is_the_verbs_refusal(root):
    reply = _rpc("runtime.gateway.introduce", note="nobody")
    assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == "no_requester"
    assert reply["error"]["data"]["code"] == "invalid_payload"


def _paired(root):
    from agent_runtime.devices.gateway_peers import record_peer

    record_peer(root, peer_install_id=PEER, secret="f" * 64, display_name="mac",
                endpoints=[{"host": "10.0.0.9", "port": 9000}], cert_fingerprint="ab" * 32, machine_id=install_address()["machine_id"])


def test_revoke_revokes_this_installs_edge_through_the_verb(root, monkeypatch):
    from agent_runtime.devices import gateway_announce
    from agent_runtime.devices.gateway_peers import lookup_peer

    told = []
    monkeypatch.setattr(gateway_announce, "announce_to_peers",
                        lambda store, payload, only=None: told.append((payload, only)) or [])
    _paired(root)
    result = _rpc("runtime.gateway.peers.revoke", peer_install_id=PEER)["result"]
    assert result["kind"] == "gateway_peer"
    assert result["revoked"] is True and result["scope"] == "this_install_only"
    assert result["announced"] is False
    assert told == [({"revoked_you": True}, [PEER])]
    assert lookup_peer(root, PEER).revoked is True


def test_revoking_an_install_nobody_paired_is_not_found(root, monkeypatch):
    from agent_runtime.devices import gateway_announce

    monkeypatch.setattr(gateway_announce, "announce_to_peers", lambda store, payload, only=None: [])
    reply = _rpc("runtime.gateway.peers.revoke", peer_install_id="inst_zzzzzzzzzzzz")
    assert reply["error"]["code"] == serve_rpc.ERR_NOT_FOUND
    assert reply["error"]["data"]["reason"] == "unknown_peer"


def test_devices_list_answers_the_verbs_own_envelope(root, capsys):
    from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code

    redeem_pairing_code(root, mint_pairing_code(root, name="phone", client_scope="d" * 64).code, device_name="phone", **hello_fields())
    result = _rpc("runtime.gateway.devices.list")["result"]
    assert result["kind"] == "list" and result["item_kind"] == "gateway_device" and result["count"] == 1
    assert "token" not in json.dumps(result) and "verifier" not in json.dumps(result)
    assert _without_volatile(result) == _without_volatile(_cli(capsys, "devices", "list"))


def test_join_hands_the_verb_its_flags(monkeypatch):
    from agent_runtime.devices.gateway_verbs import join
    from agent_runtime.serve import peer_join_hello, read_socket_owner
    from agent_runtime.vocabulary import object_envelope

    seen = []

    def verb(**flags):
        seen.append(flags)
        return object_envelope("gateway_peer", {"peer_install_id": PEER})

    monkeypatch.setattr(join, "gateway_peers_join", verb)
    result = _rpc("runtime.gateway.peers.join", payload='{"peer_code":"ABCD2345"}', expect_fingerprint="ab" * 32,
                  correlation="grant_1", account_device_id="acct_mac", host="10.0.0.9", port=9000)["result"]
    assert result["peer_install_id"] == PEER
    (flags,) = seen
    assert flags == {"payload": '{"peer_code":"ABCD2345"}', "expect_fingerprint": "ab" * 32, "correlation": "grant_1",
                     "account_device_id": "acct_mac", "host": "10.0.0.9", "port": 9000, "dial_hello": peer_join_hello, "read_owner": read_socket_owner}


def test_a_join_payload_that_is_not_json_is_the_verbs_refusal_and_dials_nothing(monkeypatch):
    from agent_runtime.serve import serve_socket

    def explode(*args, **kwargs):
        raise AssertionError("a refused payload opened a connection")

    monkeypatch.setattr(serve_socket.client, "ServeSocketClient", explode)
    reply = _rpc("runtime.gateway.peers.join", payload="{not json")
    assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == "payload_not_json"


@pytest.mark.parametrize("params", [{}, {"payload": 7}, {"payload": "ABCD2345", "host": "10.0.0.9"},
                                    {"payload": "ABCD2345", "host": "10.0.0.9", "port": "9000"},
                                    {"payload": "ABCD2345", "host": "10.0.0.9", "port": 0}])
def test_a_malformed_join_is_refused_before_the_verb(params, monkeypatch):
    from agent_runtime.devices.gateway_verbs import join

    monkeypatch.setattr(join, "gateway_peers_join", lambda **flags: pytest.fail("the verb ran"))
    assert _rpc("runtime.gateway.peers.join", **params)["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS


def test_revoke_needs_an_install_id():
    assert _rpc("runtime.gateway.peers.revoke")["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS


@pytest.mark.parametrize("method", METHODS)
def test_only_this_installs_console_may_call_them(method):
    """A paired CONSOLE device is the case that matters: right strength, wrong kind."""

    assert method in LOCAL_CONSOLE_METHODS
    tier = serve_rpc.method_tier(method)
    for caller in (RpcCaller(kind="device", device_id="dev_1", device_tier=TIER_CONSOLE),
                   RpcCaller(kind="peer", peer_install_id=PEER)):
        verdict = authorize_call(tier, caller, method=method)
        assert verdict.ok is False and verdict.reason == "scope_denied", (method, caller.kind)
    assert authorize_call(tier, STDIO_OWNER, method=method).ok is True
    assert authorize_call(tier, LOCAL_CONSOLE, method=method).ok is True


def test_attach_ensures_the_sessions_only_owner_and_hands_a_host_ticket(monkeypatch, tmp_path):
    from hermes_cli import gateway_runtime, gateway_runtime_attach
    from hermes_cli.gateway_runtime import GatewayDiscovery, GatewayEndpoint

    endpoint = GatewayEndpoint("base", "inst", 3, 1, "http://127.0.0.1:9", "none", frozenset(),
                               control_home=str(tmp_path), sessions_only=True)
    ensured, minted = [], []
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(gateway_runtime, "ensure_gateway_runtime",
                        lambda home, **kw: ensured.append(kw) or GatewayDiscovery("ready", endpoint))
    monkeypatch.setattr(gateway_runtime_attach, "mint_ticket",
                        lambda home, ep, **kw: minted.append(kw) or "tkt")
    result = _rpc("runtime.gateway.attach")["result"]
    assert ensured == [{"idle_exit": True, "sessions_only": True}] and minted == [{"scope": "host"}]
    assert result["url"] == "ws://127.0.0.1:9/api/ws" and result["ticket"] == "tkt"
    assert result["endpoint"]["control_home"] == str(tmp_path) and result["endpoint"]["sessions_only"] is True


def test_attach_with_no_owner_to_dial_is_a_conflict_naming_upstreams_verdict(monkeypatch, tmp_path):
    from hermes_cli import gateway_runtime
    from hermes_cli.gateway_runtime import GatewayDiscovery

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(gateway_runtime, "ensure_gateway_runtime",
                        lambda home, **kw: GatewayDiscovery("inaccessible", reason_code="runtime_exited", detail="x"))
    error = _rpc("runtime.gateway.attach")["error"]
    assert error["code"] == serve_rpc.ERR_CONFLICT
    assert error["data"] == {"state": "inaccessible", "reason": "runtime_exited", "detail": "x"}


def test_an_attach_says_what_the_start_under_way_says(monkeypatch, tmp_path):
    """The serve starts the owner beside its own start. An attach meanwhile joins it: one start, one verdict; one after
    a failed start asks anew."""
    from hermes_cli import gateway_runtime
    from hermes_cli.gateway_runtime import GatewayDiscovery

    asked, over = [], threading.Event()

    def ensure(home, **_how):
        asked.append(home)
        assert over.wait(10)
        return GatewayDiscovery("inaccessible", reason_code="runtime_exited", detail=f"start {len(asked)}")

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(gateway_runtime, "ensure_gateway_runtime", ensure)
    with ThreadPoolExecutor(2) as pool:
        start = pool.submit(gateway_attach.start_session_owner, tmp_path)
        wait_for(lambda: asked, 10)
        attach = pool.submit(_rpc, "runtime.gateway.attach")
        over.wait(0.1)
        over.set()
        assert attach.result(10)["error"]["data"]["detail"] == "start 1" and start.result(10) is None
    assert len(asked) == 1
    assert _rpc("runtime.gateway.attach")["error"]["data"]["detail"] == "start 2"


def test_the_serve_starts_no_owner_while_an_update_holds_the_install(monkeypatch, tmp_path):
    from agent_runtime.serve import no_new_owner
    from hermes_cli import gateway_runtime_start

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(gateway_runtime_start, "spawn_unmanaged_gateway", lambda *a, **k: pytest.fail("an owner started"))
    with no_new_owner(tmp_path):
        gateway_attach.start_session_owner(tmp_path)
        assert _rpc("runtime.gateway.attach")["error"]["data"]["reason"] == "update_paused"


@pytest.mark.parametrize("lock, socket, chats, starts", [
    (1, 1, "1", True), (1, None, "1", False), (None, 1, "1", False), (1, 1, "", False)])
def test_only_the_serve_eternia_chats_through_starts_the_owner(monkeypatch, tmp_path, lock, socket, chats, starts):
    """Not a serve that lost its root to another, not the engine inside the phone's app, not one Eternia's chats do not
    use."""
    from agent_runtime.serve_process.background_workers import BackgroundWorkers

    started = threading.Event()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", chats)
    monkeypatch.setattr(gateway_attach, "start_session_owner", lambda home: home == tmp_path and started.set())
    BackgroundWorkers._start_session_owner(SimpleNamespace(socket_lock=lock, socket_server=socket))
    assert started.wait(5 if starts else 0.05) is starts


def test_the_manifest_publishes_them_with_their_tiers_and_params():
    published = serve_rpc.manifest()
    assert set(METHODS) <= set(published["methods"])
    assert method_tier("runtime.gateway.id") == TIER_READ
    assert method_tier("runtime.gateway.devices.list") == TIER_READ
    for method in METHODS[1:4]:
        assert method_tier(method) == TIER_CONSOLE
    assert published["params"]["runtime.gateway.peers.revoke"] == ["peer_install_id"]
    assert published["params"]["runtime.gateway.peers.join"] == [
        "account_device_id", "correlation", "expect_fingerprint", "host", "payload", "port"]
