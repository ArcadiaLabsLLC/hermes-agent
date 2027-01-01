"""RT-PETS-PAIRING-GATEWAY-ID-AND-UNPAIR-HAVE-THEIR-OWN-CALLS-ON-THE-RUNNING-HERMES: the gateway verbs' typed calls.

``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` / ``.devices.list`` each call one verb
on the ``devices`` door, the body the harness CLI prints, so the claims here are: the method answers the envelope the
verb prints (one body, two doors), a refusal is the verb's own word on ``error.data``, the typed params reach the
verb as its flags, and only this install's own console may call any of them (review w1118a.77).

Killing mutations, each seen red:

* drop ``flags["port"] = port`` in ``_runtime_gateway_peers_join`` -> the verb never sees the port,
  ``test_join_hands_the_verb_its_flags`` red;
* drop ``"runtime.gateway.devices.list"`` from ``LOCAL_CONSOLE_METHODS`` -> a console-tier device may read the
  paired-device list, ``test_only_this_installs_console_may_call_them`` red.
"""

from __future__ import annotations

import contextlib
from agent_runtime.devices.hello_address import hello_fields, install_address

import argparse
import json
from types import SimpleNamespace

import pytest

from agent_runtime.serve.lifecycle import gateway_attach
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.serve_methods import LOCAL_CONSOLE_METHODS, authorize_call
from agent_runtime.vocabulary import LOCAL_CONSOLE, STDIO_OWNER, TIER_CONSOLE, TIER_READ, RpcCaller
from agent_runtime.devices.gateway_endpoints import candidates as endpoint_candidates
from agent_runtime.serve_methods.serve_rpc import method_tier

PEER = "inst_aaaaaaaaaaaa"
METHODS = (
    "runtime.gateway.id",
    "runtime.gateway.introduce",
    "runtime.gateway.peers.join",
    "runtime.gateway.devices.list",
    "runtime.gateway.devices.remove",
    "runtime.gateway.attach",
    "runtime.gateway.stop_other",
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
    from agent_runtime.devices import gateway_announce, gateway_peers_revoke
    from agent_runtime.devices.gateway_peers import lookup_peer

    told = []
    monkeypatch.setattr(gateway_announce, "announce_to_peers",
                        lambda store, payload, only=None: told.append((payload, only)) or [])
    _paired(root)
    result = gateway_peers_revoke(peer_install_id=PEER)
    assert result["kind"] == "gateway_peer"
    assert result["revoked"] is True and result["scope"] == "this_install_only"
    assert result["announced"] is False
    assert told == [({"revoked_you": True}, [PEER])]
    assert lookup_peer(root, PEER).revoked is True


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


@pytest.mark.parametrize("why, reason", [
    (None, "not_ready"), ("the chat engine stopped", "authority_unavailable"), ("an update", "update_paused"),
    ("its files were replaced", "owner_changing"), ("a person's own", "owner_not_ours"), ("another that works", "owner_finishing")])
def test_an_attach_says_why_this_serve_has_no_chats(monkeypatch, tmp_path, why, reason):
    """Another serve of this root has them, its own gateway ended, or somebody else keeps them from it: then none starts."""
    from agent_runtime.serve import no_new_owner
    from agent_runtime.serve.lifecycle.owner_change import OtherHermes, OwnerStop
    from agent_runtime.serve_process.embedded_authority import EmbeddedAuthority
    from agent_runtime.store import owner_runs_here

    def prepare(_ready):
        if why in ("a person's own", "another that works", "an update", "its files were replaced"):
            gateway_attach.make_room_for_the_owner(tmp_path)
            pytest.fail("it took the chats")
        raise RuntimeError(why)

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    person = OtherHermes("terminal", 42, 50.5, 1)
    monkeypatch.setattr(gateway_attach, "other_hermes", lambda _root: person if why == "a person's own" else None)
    monkeypatch.setattr(gateway_attach, "files_were_replaced", lambda: why == "its files were replaced")
    monkeypatch.setattr(gateway_attach, "stop_session_owner", lambda _root: OwnerStop("replying", 1))
    with no_new_owner(tmp_path) if why == "an update" else contextlib.nullcontext():
        owner_runs_here(why and EmbeddedAuthority(None, prepare))
        error = _rpc("runtime.gateway.attach")["error"]
    assert (error["code"], error["data"]["reason"]) == (serve_rpc.ERR_CONFLICT, reason)
    # MUTATION: drop it on the way and Eternia cannot say who keeps the chats, nor stop it.
    assert error["data"].get("owner") == (person._asdict() if why == "a person's own" else None)


@pytest.mark.parametrize("params", [{}, {"pid": "7", "started_at": 1.0}, {"pid": 7, "started_at": 1.0, "force": 1},
                                    {"pid": 7, "started_at": 1.0, "root": "/"}])
def test_a_stop_that_names_no_hermes_stops_none(monkeypatch, params):
    monkeypatch.setattr("agent_runtime.serve.stop_other_hermes", lambda *a, **k: pytest.fail("it was stopped"))
    assert _rpc("runtime.gateway.stop_other", **params)["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS


def test_a_terminals_hermes_that_starts_in_the_same_moment_is_looked_at_again(monkeypatch, tmp_path):
    """Upstream's gateway gives up with a word when another holds the lock; the next try finds out who."""
    from agent_runtime.serve_process import embedded_authority
    from gateway import run_bootstrap

    asked = []

    def prepare(_ready):
        asked.append(1)
        if len(asked) == 3:
            raise RuntimeError("the third try")

    async def lost(**_how):
        return len(asked) == 1

    monkeypatch.setattr(run_bootstrap, "start_gateway", lost)
    monkeypatch.setattr(embedded_authority, "TRY_AGAIN_AFTER", (0.0, 0.0, 0.0))
    with pytest.raises(Exception, match="the third try"):
        embedded_authority.EmbeddedAuthority(None, prepare).start()


@pytest.mark.parametrize("lock, socket, chats, runs, begins", [
    (1, 1, "1", True, True), (1, 1, "", True, False), (1, None, "1", False, False), (None, 1, "1", False, False)])
def test_only_the_serve_that_holds_its_root_runs_the_chats(monkeypatch, tmp_path, lock, socket, chats, runs, begins):
    """Not one that lost its root to another. It begins by itself for an Eternia, else when somebody asks."""
    from agent_runtime.serve_process.background_workers import BackgroundWorkers
    from agent_runtime.serve_process.embedded_authority import EmbeddedAuthority
    from agent_runtime.store import owner_in_this_process

    begun = []
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", chats)
    monkeypatch.setattr(EmbeddedAuthority, "begin", lambda self: begun.append(self))
    serve = SimpleNamespace(socket_lock=lock, socket_server=socket, shell=SimpleNamespace(kind="daemon"))
    BackgroundWorkers._start_session_owner(serve)
    assert (owner_in_this_process() is not None, bool(begun)) == (runs, begins)
    BackgroundWorkers._stop_session_owner(serve)
    assert owner_in_this_process() is None


def test_the_manifest_publishes_them_with_their_tiers_and_params():
    published = serve_rpc.manifest()
    assert set(METHODS) <= set(published["methods"])
    assert method_tier("runtime.gateway.id") == TIER_READ
    assert method_tier("runtime.gateway.devices.list") == TIER_READ
    for method in METHODS[1:3]:
        assert method_tier(method) == TIER_CONSOLE
    assert published["params"]["runtime.gateway.peers.join"] == [
        "account_device_id", "correlation", "expect_fingerprint", "host", "payload", "port"]
