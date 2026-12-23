"""Two phones of one account: the one makes a code, the other shows it on the first one's listener for a grant, and then
uses its agents as a computer does. Real sockets, real TLS, a real pin and real proofs throughout."""

from __future__ import annotations

import json

import pytest

from agent_runtime.devices import install_address
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.peer_calls import grants
from agent_runtime.peer_calls.pair_call import dialer, introduction
from agent_runtime.serve import ServeSocketClient
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.peer_calls._phone_and_computer import _phone_root, phone  # noqa: F401 - the fixture
from tests.agent_runtime.peer_calls.test_pair_call import ROOT_TOKEN, WAIT, _Engine, _rpc, _until
from tests.agent_runtime.serve_hellos import lane_hello

HOST, ACCOUNT = "127.0.0.1", "d" * 64


def machine():
    return install_address()["machine_id"]


def owner(engine, method, **params):
    """What the engine answers its own Eternia."""
    context = RpcContext(caller=STDIO_OWNER, reverse_lanes=lambda: engine.lanes, phone_account_scope=lambda: ACCOUNT)
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": f"runtime.gateway.{method}",
                                     "params": params}, context)


def shown(made, *, install, **other):
    """How the asking phone's Eternia hands its engine the code it read from the account."""
    return {"account_device_id": "acct_lender", "install_id": install, "machine_id": machine(), "host": HOST,
            **{key: made[key] for key in ("port", "cert_fingerprint", "code_id", "code")}, **other}


@pytest.fixture
def asks(tmp_path, monkeypatch):
    """The phone that asks: an engine on its own store."""
    monkeypatch.setattr(dialer, "_BACKOFF_FIRST", 0.05)
    monkeypatch.setattr(dialer, "_BACKOFF_MAX", 0.2)
    engine = _Engine(tmp_path / "asks-root", "asks")
    yield engine
    engine.close()


@pytest.fixture
def lends(tmp_path):
    """The phone that is asked, listening; its account can move, and its listener charges no reject penalty."""
    engine = _Engine(tmp_path / "lends-root", "lends")
    engine.account = ACCOUNT
    engine.calls._listener_options.update(phone_account_scope=lambda: engine.account,
                                          server_options={"reject_penalty_seconds": 0.0})
    assert engine.calls.listen(host=HOST)["outcome"] == "listening"
    yield engine
    engine.close()


def introduced(lends, asks, **other):
    return owner(lends, "reverse.introduce", **{"for_device": "acct_asks", "for_install": asks.install,
                                                "for_machine": machine(), **other})["result"]


def test_a_phone_keeps_the_grant_it_got_and_uses_the_others_agents_until_it_is_taken_back(phone, asks):  # noqa: F811
    far = ensure_install_identity(_phone_root()).install_id
    assert phone.rpc("runtime.gateway.call.listen", {"host": HOST})["result"]["outcome"] == "listening"
    made = phone.rpc("runtime.gateway.reverse.introduce", {
        "for_device": "acct_asks", "for_install": asks.install, "for_machine": machine()})["result"]
    got = owner(asks, "reverse.join", **shown(made, install=made["phone_install_id"]))["result"]
    [grant] = phone.rpc("runtime.gateway.reverse.lanes")["result"]["grants"]
    assert (grant["computer_install_id"], grant["pairing_device_id"]) == (asks.install, "acct_asks")

    way = {"install_id": far, "machine_id": machine(), "host": HOST, "computer_id": got["computer_id"],
           "token": got["token"], "port": made["port"], "cert_fingerprint": made["cert_fingerprint"]}
    owner(asks, "call.dial", **way)
    call = _until(lambda: asks.calls.registry.get(far), what="the call")
    eternia = ServeSocketClient(HOST, asks.loopback_port, timeout_seconds=WAIT)
    eternia.connect()
    try:
        lane = eternia.hello(token=ROOT_TOKEN, client="eternia", call_attach=far)["lane_id"]
        hello = lane_hello(eternia, computer_id=got["computer_id"], token=got["token"], lane_id=lane, client="eternia")
        assert hello["event"] == "hello_ok" and "result" in _rpc(eternia, "runtime.health")
    finally:
        eternia.close()

    for _ in range(2):  # each read drops what no longer stands
        [kept] = owner(asks, "reverse.lanes")["result"]["accepted"]
        assert (kept["account_device_id"], kept["phone_install_id"]) == ("acct_lender", far)
    stored = [path.read_text(errors="replace") for root in (asks.root, _phone_root())
              for path in root.rglob("*") if path.is_file()]
    said = json.dumps([asks.events, phone.sink.frames()])
    for secret in (made["code"], got["token"]):
        assert not any(secret in text for text in stored)
    assert said.count(made["code"]) == 1 and got["token"] not in said  # the answer to its own Eternia

    phone.rpc("runtime.gateway.reverse.revoke", {"computer_install_id": asks.install})
    _until(lambda: not call.is_open, what="the line closing")
    _until(lambda: [d["last_failure"] for d in owner(asks, "call.calls")["result"]["dialing"]] == ["refused:bad_proof"],
           what="the refused redial")
    owner(asks, "reverse.decline", device_id="acct_lender")
    assert owner(asks, "reverse.lanes")["result"]["accepted"] == []


def test_a_code_lets_one_phone_in_once(lends, asks):
    made = introduced(lends, asks)
    assert "result" in owner(asks, "reverse.join", **shown(made, install=lends.install))
    [grant] = grants.list_grants(lends.root)
    again = owner(asks, "reverse.join", **shown(made, install=lends.install))
    assert again["error"]["data"]["reason"] == "refused" and grants.list_grants(lends.root) == [grant]


@pytest.mark.parametrize("wrong", ["machine", "install", "late", "account", "code", "newer", "closed"])
def test_a_code_is_for_one_device_in_time(lends, asks, wrong, monkeypatch):
    """Every cause reads the same to the one who asks, a code that was tried is gone, and no grant is made."""
    made = introduced(lends, asks, **{"machine": {"for_machine": "mach_" + "0" * 32},
                                      "install": {"for_install": "install-else"}}.get(wrong, {}))
    right = made["code"]
    if wrong == "late":
        now = lends.calls.introductions._clock()
        monkeypatch.setattr(lends.calls.introductions, "_clock", lambda: now + introduction.CODE_TTL_SECONDS + 1)
    elif wrong == "account":
        lends.account = "e" * 64
    elif wrong == "code":
        made["code"] = "0" * 64
    elif wrong == "newer":
        introduced(lends, asks)
    elif wrong == "closed":
        owner(lends, "call.unlisten")
        assert owner(lends, "reverse.introduce", for_device="acct_asks", for_install=asks.install,
                     for_machine=machine())["error"]["data"]["reason"] == "listener_unavailable"
        made["port"] = lends.calls.listen(host=HOST)["port"]
    seen = []
    read = ServeSocketClient.read_frame
    monkeypatch.setattr(ServeSocketClient, "read_frame", lambda self: seen.append(read(self)) or seen[-1])
    for code in (made["code"], right):
        refused = owner(asks, "reverse.join", **shown({**made, "code": code}, install=lends.install))
        assert refused["error"]["data"]["reason"] == "refused"
        assert seen[-1] == {"event": "hello_rejected", "reason": "bad_proof"}
    assert grants.list_grants(lends.root) == [] and owner(asks, "reverse.lanes")["result"]["accepted"] == []


def test_an_answer_that_does_not_arrive_leaves_no_grant(lends, asks):
    class Gone:
        def emit(self, _frame):
            raise OSError("closed")

    introduced(lends, asks)
    [held] = lends.calls.introductions._held.values()
    assert not lends.calls._issue_grant(Gone(), held) and grants.list_grants(lends.root) == []
