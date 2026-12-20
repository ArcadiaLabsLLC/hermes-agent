"""Real grant proofs and dispatch. Account authority comes from the phone host only."""
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace
import json

import pytest

from agent_runtime.serve import caller_for_connection
from agent_runtime.chat_turn import read_chat_turn_receipt
from agent_runtime.chats import current_chat_principal
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth.proof import grant_dial_proof, reverse_lane_proof
from agent_runtime.peer_calls.pair_call.calls import LaneBinding, call_lane_authenticator
from agent_runtime.peer_calls.pair_call.listener import grant_listener_authenticator
from agent_runtime.peer_calls import grants
from agent_runtime.peer_calls.reverse_lane import offer
from agent_runtime.peer_calls.reverse_lane.lanes import ReverseLanes, lane_authenticator
from agent_runtime.serve import RpcContext, serve_rpc
from agent_runtime.serve.rpc.serve_rpc.protocol import defer_or_inline

A, B = "a" * 64, "b" * 64
STRICT = "runtime.skills.installed.list"  # install-wide: it never hears the account (account_fence)
TURN = "runtime.chat.message"


def call(context, method, **params):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method=method, params=params), context)


class Phone:
    def __init__(self, root):
        self.root = root
        self.account = A
        self.spawned = []
        self.machine = hello_fields()["machine_id"]
        self.lanes = ReverseLanes(root, phone_account_scope=self.signed_in)
        self.owner = RpcContext(reverse_lanes=lambda: self.lanes, phone_account_scope=self.signed_in)
        self.way = dict(host="localhost", port=8443, computer_install_id="desktop", device_id="dev-phone",
                        token="test-token", cert_fingerprint="f" * 64, level="account", machine_id=self.machine)
        ensure_install_identity(root)

    def signed_in(self):
        return self.account

    def grant(self):
        return grants.grant_computer(self.root, computer_install_id="desktop", pairing_device_id="dev-phone",
                                     computer_machine_id=self.machine, phone_account_scope=self.signed_in)

    def prove(self, credential, route="lane"):
        nonce, lane = "1" * 64, "a" * 32
        frame = dict(hello_fields(), device_id=credential.computer_id)
        options = {"phone_account_scope": self.signed_in}
        if route == "listener":
            frame.update(pair_call={}, proof=grant_dial_proof(credential.token, nonce, port=8443,
                                                              computer_id=credential.computer_id))
            return grant_listener_authenticator(self.root, **options)(frame, nonce, 8443)
        frame.update(proof=reverse_lane_proof(credential.token, nonce, lane_id=lane, device_id=credential.computer_id))
        if route == "call":
            binding = LaneBinding("call", lane, SimpleNamespace(install_id="desktop"))
            return call_lane_authenticator(self.root, **options)(frame, nonce, binding)
        return lane_authenticator(self.root, **options)(frame, nonce, lane)

    def connect(self):
        proof = self.prove(self.grant())
        assert proof.ok
        connection = SimpleNamespace(authenticated=True, key="conn-1", transport="gateway",
                                     computer_grant=proof.computer_grant, computer_id=proof.computer_id)
        return RpcContext(caller=caller_for_connection(connection), computer_binding=proof.computer_binding,
                          spawn_chat_turn=lambda *args: self.spawned.append(args))


@pytest.fixture
def phone(tmp_path):
    phone = Phone(tmp_path)
    yield phone
    phone.lanes.close()


def test_only_the_host_can_issue_and_reoffer(phone, monkeypatch):
    sent = []
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: sent.append(kw))
    monkeypatch.setattr(offer, "ask_held", lambda **kw: {"ok": True})
    grant = "runtime.gateway.reverse.grant"
    for bad in (None, "broken", ""):
        phone.account = bad
        reply = call(phone.owner, grant, **phone.way, client_scope=A)
        assert reply["error"]["data"]["reason"] == "device_account_unbound"
        assert not sent and not grants.list_grants(phone.root)
    phone.account = A
    first = call(phone.owner, grant, **phone.way, client_scope=B)
    assert "result" in first, first
    original, = grants.list_grants(phone.root)
    assert original.client_scope == A
    assert "client_scope" not in sent[0]["params"]
    second = call(phone.owner, "runtime.gateway.reverse.reoffer", **phone.way)
    assert "result" in second, second
    current, = grants.list_grants(phone.root)
    assert current.client_scope == A and current.computer_id != original.computer_id
    phone.account = B
    assert "error" in call(phone.owner, "runtime.gateway.reverse.reoffer", **phone.way)
    assert grants.list_grants(phone.root) == [current] and len(sent) == 2


def test_a_deferred_grant_never_changes_account(phone, monkeypatch):
    work = []
    owner = replace(phone.owner, spawn_reply=lambda build: work.append(build) or True)
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: pytest.fail("offered after account switch"))
    call(owner, "runtime.gateway.reverse.grant", **phone.way)
    phone.account = B
    assert "error" in work.pop()() and not grants.list_grants(phone.root)


def test_reoffer_cannot_restore_a_revoked_grant(phone, monkeypatch):
    issued = phone.grant()

    def revoke(**kwargs):
        grants.revoke_grant(phone.root, issued.computer_id)
        return {"ok": True}

    monkeypatch.setattr(offer, "ask_held", revoke)
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: pytest.fail("offered a revoked grant"))
    assert "error" in call(phone.owner, "runtime.gateway.reverse.reoffer", **phone.way)
    assert not grants.list_grants(phone.root)


@pytest.mark.parametrize("route", ["lane", "call", "listener"])
def test_each_transport_requires_a_bound_account(phone, route):
    credential = phone.grant()
    assert phone.prove(credential, route).ok
    phone.account = B
    assert not phone.prove(credential, route).ok
    phone.account = A
    path = phone.root / "gateway" / grants.REVERSE_GRANTS_FILENAME
    data = json.loads(path.read_text())
    del data["grants"][credential.computer_id]["client_scope"]
    path.write_text(json.dumps(data))
    assert not phone.prove(credential, route).ok
    assert not grants.list_grants(phone.root)


def test_omitted_scope_inherits_and_conflict_stops_before_admission(phone):
    context = phone.connect()
    params = dict(persona_id="qa", new_session=True, message="hello")
    reply = call(context, TURN, **params, turn_request_id="omitted")
    assert "result" in reply, reply
    _, argv, _ = phone.spawned.pop()
    assert argv[argv.index("--client-scope") + 1] == A
    conflict = call(context, TURN, **params, turn_request_id="spoof", client_scope=B)
    assert conflict["error"]["data"]["reason"] == "device_account_mismatch"
    assert not phone.spawned and read_chat_turn_receipt("spoof") is None


@pytest.mark.parametrize("change", ["missing", "wrong_id", "revoked", "replaced", "switched", "signed_out"])
def test_open_connection_loses_authority_before_admission(phone, change):
    context = phone.connect()
    if change == "missing":
        context = replace(context, computer_binding=None)
    elif change == "wrong_id":
        context = replace(context, caller=replace(context.caller, computer_id="cmp-other"))
    elif change == "revoked":
        grants.revoke_grant(phone.root, context.caller.computer_id)
    elif change == "replaced":
        phone.grant()
    else:
        phone.account = B if change == "switched" else None
    result = call(context, TURN, persona_id="qa", message="hello", new_session=True,
                  turn_request_id="stale", client_scope=A)
    assert result["error"]["data"]["reason"] == "device_account_unbound"
    assert not phone.spawned and read_chat_turn_receipt("stale") is None


@pytest.mark.parametrize("method, expected", [(STRICT, {}), ("runtime.persona.list", {"client_scope": A})])
def test_strict_and_deferred_handlers_keep_an_immutable_principal(phone, monkeypatch, method, expected):
    work = []
    context = replace(phone.connect(), spawn_reply=lambda build: work.append(build) or True)

    def strict(rid, params, request):
        assert params == expected
        with pytest.raises(FrozenInstanceError):
            request.principal.client_scope = B

        def build():
            assert current_chat_principal() == request.principal
            return {"result": request.principal.client_scope}

        return defer_or_inline(rid, method, request, build)

    monkeypatch.setitem(serve_rpc._METHODS, method, strict)
    call(context, method)
    assert current_chat_principal() is None
    assert work.pop()() == {"result": A}
    call(context, method)
    grants.revoke_grant(phone.root, context.caller.computer_id)
    assert work.pop()()["error"]["data"]["reason"] == "device_account_unbound"


def test_no_host_no_grant_even_with_well_formed_wire_identity(phone, monkeypatch):
    context = replace(phone.owner, phone_account_scope=None)
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: pytest.fail("unbound offer"))
    reply = call(context, "runtime.gateway.reverse.grant", **phone.way, client_scope=A)
    assert reply["error"]["data"]["reason"] == "device_account_unbound"
    assert not grants.list_grants(phone.root)
    with pytest.raises(grants.GrantUnavailable):
        grants.grant_computer(phone.root, computer_install_id="desktop", pairing_device_id="dev-phone",
                              computer_machine_id=phone.machine, phone_account_scope=None)


def test_revocation_during_a_deferred_read_withholds_the_result(phone, monkeypatch):
    context = phone.connect()
    work = []
    context = replace(context, spawn_reply=lambda build: work.append(build) or True)

    def read(rid, params, request):
        def build():
            grants.revoke_grant(phone.root, context.caller.computer_id)
            return {"result": "private"}

        return defer_or_inline(rid, STRICT, request, build)

    monkeypatch.setitem(serve_rpc._METHODS, STRICT, read)
    call(context, STRICT)
    reply = work.pop()()
    assert "error" in reply and "private" not in str(reply)


def test_reoffer_revalidates_the_host_after_a_network_wait(phone, monkeypatch):
    issued = phone.grant()

    def switch(**kwargs):
        phone.account = B
        return {"ok": True, "accepted": issued.computer_id}

    monkeypatch.setattr(offer, "ask_held", switch)
    reply = call(phone.owner, "runtime.gateway.reverse.reoffer", **phone.way)
    assert reply["error"]["data"]["reason"] == "device_account_unbound"


def test_reoffer_cannot_overwrite_a_concurrent_replacement(phone, monkeypatch):
    phone.grant()
    issue = grants.grant_computer
    replacements = []

    def concurrent_issue(*args, **kwargs):
        replacements.append(issue(phone.root, computer_install_id="desktop", pairing_device_id="dev-phone",
                                  computer_machine_id=phone.machine, phone_account_scope=phone.signed_in))
        return issue(*args, **kwargs)

    monkeypatch.setattr(offer, "ask_held", lambda **kw: {"ok": True})
    monkeypatch.setattr(grants, "grant_computer", concurrent_issue)
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: pytest.fail("overwrote a newer grant"))
    assert "error" in call(phone.owner, "runtime.gateway.reverse.reoffer", **phone.way)
    current, = grants.list_grants(phone.root)
    assert current.computer_id == replacements[0].computer_id


def test_embedded_host_supplies_the_grant_binding(phone, tmp_path, monkeypatch):
    from tests.agent_runtime.serve_transport_parity import rpc, run_in_memory

    offered = []
    monkeypatch.setattr(offer, "_one_shot", lambda **kw: offered.append(kw))
    app = tmp_path / "embedded"
    request = rpc("grant", "runtime.gateway.reverse.grant", dict(phone.way, client_scope=B))
    frames = run_in_memory([request], app, monkeypatch, phone_account_scope=phone.signed_in)
    reply, = [frame for frame in frames if frame.get("id") == "grant" and "jsonrpc" in frame]
    assert "result" in reply, reply
    assert offered and "client_scope" not in offered[0]["params"]
    from agent_runtime.install_roots import roots

    stored = grants.lookup_grant(roots.store_root(), reply["result"]["computer_id"])
    assert stored.client_scope == A
