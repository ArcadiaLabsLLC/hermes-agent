"""Any two of your devices keep one call between their engines, whichever opens it first.

Row ``RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST``. Two
engines, each on its own store root with its real gateway listener (TLS, the device store, the hello
hook) and its real lane admitter (``call_lane_authenticator``), each paired as a device on the other.
Real sockets, real TLS, a real pin, real HMAC proofs throughout; only the dispatcher behind each lane
is the test's, so a request's answer names the engine that applied it.

Killing mutations (each named at its line):

* ``registry.kept_call``: keep the later call; compare the ids in opposite order (``max``);
* ``PairCalls.accept``: give the accepted call no lane admitter (``on_lane_open=None``), and the
  dialled side's requests are never answered on the shared call;
* ``envelope.address_refusal``: check the namespace before the machine;
* ``PairCall._answer_for``: match an answer by request id alone;
* ``CallDialer._run``: the side that accepted a dropped call does not redial;
* ``call_lane_authenticator``: drop the grant arm, and the computer's Eternia is refused on the
  phone's lane.

The phone's call door (hermes row
``RT-ACCOUNT-ONLY-YOUR-PHONES-ENGINE-OPENS-A-PRIVATE-DOOR-IN-THE-APP-SO-ETERNIA-JOINS-ITS-CALLS``, owner
2026-11-26 "Option 2, private door"): the phone is the REAL embedded serve (``EmbeddedShell``), and its
Eternia is a client on the socket FILE that serve opens, over real AF_UNIX sockets:

* ``SocketBoot._boot_socket_lane``: skip ``_boot_call_door`` (the embedded serve's door unopened, its
  ``socket`` block ``disabled``), and the phone's Eternia cannot reach its computer;
* ``SocketBoot._open_call_door``: drop ``path`` from the ``socket`` block, and the greeting no longer
  names the door;
* ``SocketBoot._open_call_door``: bind in the store root instead of the host's ``call_door_dir``, and
  a phone-deep store root's door reads ``error:path_too_long``;
* ``SocketBoot._open_call_door``: pass an authenticator that admits any hello, and a hello without the
  root's proof is admitted;
* ``SocketBoot._open_call_door``: dispatch through ``_handle_socket_line``, and an ordinary method line
  on the door is answered.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import pytest

from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.devices.gateway_tls import ensure_certificate, server_ssl_context
from agent_runtime.devices.hello_address import hello_fields, install_address
from agent_runtime.peer_calls.pair_call import dialer as dialer_module
from agent_runtime.peer_calls.pair_call.call import PairCall
from agent_runtime.peer_calls.pair_call.calls import CallWay, call_lane_authenticator
from agent_runtime.peer_calls.pair_call.envelope import MISMATCH_INSTALL, MISMATCH_MACHINE, MISMATCH_NAMESPACE, wrap
from agent_runtime.peer_calls.reverse_lane.lanes import ReverseLanes, handoff
from agent_runtime.devices.serve_gateway_auth import DeviceCredential, PairingCode, mint_pairing_code, redeem_pairing_code
from agent_runtime.peer_calls import grants
from agent_runtime.serve import ServeSocketClient
from agent_runtime.serve import ConnectionAdmitter
from agent_runtime.serve import ServeSocketServer
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.serve_methods import caller_for_connection
from agent_runtime.vocabulary import STDIO_OWNER
from functools import partial
from agent_runtime.peer_calls import authenticate_hello

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.peer_calls._phone_and_computer import _Phone, _Pipe, _Sink, _phone_root, _rpc, phone
from tests.agent_runtime.serve_hellos import lane_hello

WAIT = 20.0
ROOT_TOKEN = "computer-root-token-" + "b" * 40


def _until(predicate, timeout: float = WAIT, what: str = "condition"):
    return wait_for(predicate, timeout, interval=0.02, what=what)


def lane_device_hello(client, *, call: PairCall, device_id: str, token: str):
    """A computer's own hello on a lane it opened, as the device it is paired as on the far side."""
    from agent_runtime.devices import call_lane_proof

    challenge = client.next_frame(WAIT)
    if not isinstance(challenge, dict) or challenge.get("event") != "server_hello":
        return challenge
    client.send({"op": "hello", "client": "test", "device_id": device_id, **hello_fields(),
                 "proof": call_lane_proof(token, str(challenge.get("nonce") or ""), call_id=call.call_id,
                                          lane_id=client.lane_id, device_id=device_id)})
    return client.next_frame(WAIT)


class _Engine:
    """One device's engine: its gateway listener, its calls and a dispatcher that names it."""

    def __init__(self, root: Path, name: str) -> None:
        self.root, self.name = root, name
        certificate = ensure_certificate(root)
        assert certificate.ok
        self.fingerprint = certificate.fingerprint
        self.install = ensure_install_identity(root).install_id
        self.events: list[dict] = []
        self.served: list[tuple[str, str | None]] = []
        self.release = threading.Event()

        def dispatch(line: str, connection) -> None:
            message = json.loads(line)
            rid, method = message.get("id"), message.get("method")
            if str(method).startswith(("runtime.", "peer.")):  # the serve's own dispatcher, as the caller proved
                context = serve_rpc.RpcContext(caller=caller_for_connection(connection))
                connection.emit(serve_rpc.handle_request(message, context))
                return
            self.served.append((rid, method))
            if method == "test.hold":
                self.release.wait(WAIT)
                result = {"held": True, "served_by": name}
            else:
                result = {"served_by": name, "caller_device": connection.device_id}
            connection.emit({"jsonrpc": "2.0", "id": rid, "result": result})

        def lane_admitter() -> ConnectionAdmitter:
            return ConnectionAdmitter(
                root, boot_id=f"{name}-lanes", dispatch_line=dispatch, may_send_pictures=lambda c: False,
                hello_payload=lambda message, c: {"event": "hello_ok", "transport": c.transport,
                                                  "install": install_address()},
                token_provider=lambda: None, authenticator=call_lane_authenticator(root, phone_account_scope=lambda: "d" * 64),
                transport_name="gateway", reject_penalty_seconds=0.0)

        self.lanes = ReverseLanes(root, phone_account_scope=lambda: "d" * 64, call_admitter_factory=lane_admitter, log=self.events.append)
        self.calls = self.lanes.calls
        hook = lambda admitter, connection, reader, message: handoff(
            self.lanes, admitter, connection, reader, message)
        self.gateway = ServeSocketServer(
            root, boot_id=f"{name}-boot", dispatch_line=lambda line, c: None, may_send_pictures=lambda c: False,
            hello_payload=lambda message, c: {"event": "hello_ok", "install": install_address()},
            token_provider=lambda: None, authenticator=partial(authenticate_hello, root),
            ssl_context=server_ssl_context(root), host="127.0.0.1", transport_name="gateway",
            handoff=hook, reject_penalty_seconds=0.0)
        self.port = self.gateway.bind()
        self.gateway.start_accepting()
        #: The machine owner's own lane (its Eternia attaches here with ``call_attach``).
        self.loopback = ServeSocketServer(
            root, boot_id=f"{name}-boot", dispatch_line=lambda line, c: None, may_send_pictures=lambda c: False,
            hello_payload=lambda message, c: {"event": "hello_ok"}, token_provider=lambda: ROOT_TOKEN,
            host="127.0.0.1", handoff=hook, reject_penalty_seconds=0.0)
        self.loopback_port = self.loopback.bind()
        self.loopback.start_accepting()
        #: This engine's credential on each other engine, by that engine's name.
        self.credentials: dict[str, DeviceCredential] = {}

    def pair_on(self, other: _Engine) -> None:
        code = mint_pairing_code(other.root, name=self.name, client_scope="d" * 64)
        assert isinstance(code, PairingCode)
        credential = redeem_pairing_code(other.root, code.code, **hello_fields())
        assert isinstance(credential, DeviceCredential)
        self.credentials[other.name] = credential

    def pair_unbound_on(self, other: _Engine) -> None:
        """A pairing bound to no account, as one made before pairings bound one (none is minted any more)."""

        from agent_runtime.devices.serve_gateway_auth import read_pairing, store_lock, write_pairing

        code = mint_pairing_code(other.root, name=self.name, client_scope="d" * 64)
        with store_lock(other.root):
            state = read_pairing(other.root)
            del state["pending"][code.request_id]["client_scope"]
            write_pairing(other.root, state)
        credential = redeem_pairing_code(other.root, code.code, **hello_fields())
        assert isinstance(credential, DeviceCredential)
        self.credentials[other.name] = credential

    def way_to(self, other: _Engine) -> CallWay:
        credential = self.credentials[other.name]
        return CallWay(host="127.0.0.1", port=other.port, cert_fingerprint=other.fingerprint,
                       machine_id=install_address()["machine_id"], install_id=other.install,
                       device_id=credential.device_id, token=credential.token)

    def call_to(self, other: _Engine) -> PairCall | None:
        return self.calls.registry.get(other.install)

    def lane_client(self, other: _Engine):
        call = self.call_to(other)
        assert call is not None
        lane = call.open_lane()
        client = call.client(lane)
        credential = self.credentials[other.name]
        reply = lane_device_hello(client, call=call, device_id=credential.device_id, token=credential.token)
        assert isinstance(reply, dict) and reply.get("event") == "hello_ok", reply
        return call, client

    def close(self) -> None:
        self.release.set()
        self.lanes.close()
        self.gateway.close()
        self.loopback.close()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(dialer_module, "_BACKOFF_FIRST", 0.05)
    monkeypatch.setattr(dialer_module, "_BACKOFF_MAX", 0.2)
    a, b = _Engine(tmp_path / "a-root", "a"), _Engine(tmp_path / "b-root", "b")
    try:
        a.pair_on(b)
        b.pair_on(a)
        low, high = sorted((a, b), key=lambda engine: engine.install)
        yield low, high
    finally:
        a.close()
        b.close()


def _one_shared_call(x: _Engine, y: _Engine) -> PairCall:
    """Both sides hold exactly one open call to the other, and it is the same call."""

    def same():
        cx, cy = x.call_to(y), y.call_to(x)
        return cx if cx is not None and cy is not None and cx.call_id == cy.call_id else None

    return _until(same, what="one shared call")


def _both_dial(low: _Engine, high: _Engine) -> PairCall:
    """Both sides keep dialling; the call they settled on. A second call that crossed the first closes one of the two,
    so a call shared for a moment is not the kept one yet."""

    low.calls.dial(low.way_to(high))
    high.calls.dial(high.way_to(low))

    def kept():
        dialers = [engine.calls.status()["dialing"][0] for engine in (low, high)]
        if any(dialer["state"] != "connected" for dialer in dialers):
            return None
        call = _one_shared_call(low, high)
        crossed = all(dialer["calls_made"] for dialer in dialers)
        return call if not crossed or call.dialer_install == low.install else None

    return _until(kept, what="the kept call")


# ── one call per pair ────────────────────────────────────────────────────────


@pytest.mark.parametrize("first", ["low", "high"])
def test_two_engines_that_dial_each_other_keep_the_lower_dialers_call(pair, first):
    low, high = pair
    one, two = (low, high) if first == "low" else (high, low)
    earlier = one.calls.dial_once(one.way_to(two))
    assert isinstance(earlier, PairCall)
    _one_shared_call(low, high)
    later = two.calls.dial_once(two.way_to(one))
    assert isinstance(later, PairCall)
    _until(lambda: not (earlier.is_open and later.is_open), what="a duplicate closed")
    kept = _one_shared_call(low, high)
    assert kept.dialer_install == low.install
    assert high.call_to(low).dialer_install == low.install
    loser = later if first == "low" else earlier
    _until(lambda: not loser.is_open, what="the higher dialer's call closed")
    # Settled: nothing else is closed afterwards.
    time.sleep(0.3)
    assert _one_shared_call(low, high).call_id == kept.call_id


def test_the_kept_call_carries_both_sides_requests_and_both_answers(pair):
    low, high = pair
    shared = _both_dial(low, high)
    call, client = low.lane_client(high)
    assert call.call_id == shared.call_id
    answer = client.request("test.who", timeout=WAIT)
    assert answer["result"] == {"served_by": high.name, "caller_device": low.credentials[high.name].device_id}
    back_call, back = high.lane_client(low)
    assert back_call.call_id == shared.call_id
    answer = back.request("test.who", timeout=WAIT)
    assert answer["result"] == {"served_by": low.name, "caller_device": high.credentials[low.name].device_id}
    # Still the one call, carrying both directions.
    assert _one_shared_call(low, high).call_id == shared.call_id
    assert len(low.calls.status()["calls"]) == 1 and len(high.calls.status()["calls"]) == 1


# ── every frame names its receiver ───────────────────────────────────────────


def _raw(call: PairCall, frame: dict) -> None:
    with call._send_lock:
        call._sock.sendall((json.dumps(frame) + "\n").encode("utf-8"))


def test_a_frame_for_another_machine_is_dropped_before_its_namespace_is_read(pair):
    low, high = pair
    low.calls.dial_once(low.way_to(high))
    _one_shared_call(low, high)
    call, client = low.lane_client(high)
    request = lambda rid: json.dumps({"jsonrpc": "2.0", "id": rid, "method": "test.who"})
    far = call.far
    _raw(call, {"lane": client.lane_id, "to": "machine:machine_someone_else/namespace:elsewhere",
                "install": far.install_id, "line": request("wrong-machine")})
    _raw(call, {"lane": client.lane_id, "to": f"machine:{far.machine_id}/namespace:elsewhere",
                "install": far.install_id, "line": request("wrong-namespace")})
    _raw(call, {"lane": client.lane_id, "to": far.to(), "install": "another-install",
                "line": request("wrong-install")})
    _raw(call, wrap(client.lane_id, far, {"line": request("addressed")}))
    _until(lambda: ("addressed", "test.who") in high.served, what="the addressed request served")
    reasons = [e["reason"] for e in high.events if e.get("event") == "pair_call_address_mismatch"]
    assert reasons == [MISMATCH_MACHINE, MISMATCH_NAMESPACE, MISMATCH_INSTALL]
    served = {rid for rid, _ in high.served}
    assert not served & {"wrong-machine", "wrong-namespace", "wrong-install"}


def test_an_answer_on_another_lane_is_not_delivered(pair):
    low, high = pair
    low.calls.dial_once(low.way_to(high))
    shared = _one_shared_call(low, high)
    _call, first = low.lane_client(high)
    _call, second = low.lane_client(high)
    answers: list[dict] = []
    worker = threading.Thread(target=lambda: answers.append(first.request("test.hold", timeout=WAIT,
                                                                           request_id="r-1")))
    worker.start()
    _until(lambda: ("r-1", "test.hold") in high.served, what="the held request at the far engine")
    far_side = high.call_to(low)
    assert far_side.call_id == shared.call_id
    # An answer to r-1 arrives on the OTHER lane: it settles nothing.
    far_side.send_line(second.lane_id, json.dumps({"jsonrpc": "2.0", "id": "r-1", "result": {"forged": True}}))
    time.sleep(0.3)
    assert answers == []
    high.release.set()
    worker.join(WAIT)
    assert answers and answers[0]["result"] == {"held": True, "served_by": high.name}


# ── a drop ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("redialer", ["dialer", "accepter"])
def test_a_killed_call_fails_its_requests_and_both_sides_redial(pair, redialer):
    low, high = pair
    killed = _both_dial(low, high)
    dialled_by = low if killed.dialer_install == low.install else high
    accepted_by = high if dialled_by is low else low
    # Only one side can reach the other afterwards: the side that must redial keeps its way out,
    # and the other side's listener closes so only that side's dial can connect.
    must_redial = dialled_by if redialer == "dialer" else accepted_by
    _call, client = low.lane_client(high)
    answers: list[dict] = []
    worker = threading.Thread(target=lambda: answers.append(client.request("test.hold", timeout=WAIT)))
    worker.start()
    _until(lambda: any(method == "test.hold" for _, method in high.served), what="the request in flight")
    must_redial.gateway.close()
    held = low.call_to(high)
    held._sock.shutdown(socket.SHUT_RDWR)
    worker.join(WAIT)
    assert answers == [{"ok": False, "reason": "link_closed", "dispatched": True, "confirmed": False}]
    back = _one_shared_call(low, high)
    assert back.call_id != killed.call_id
    assert back.dialer_install == must_redial.install


# ── a refused dial: the owner's Eternia reads why ─────────────────────────────
# Hermes row ``RT-PKG-A-DEVICE-REFUSED-BY-ITS-PAIRED-DEVICE-SAYS-PAIR-AGAIN-NOT-UNREACHABLE``.


def _attach(engine: _Engine, far_install: str) -> dict:
    eternia = ServeSocketClient("127.0.0.1", engine.loopback_port, timeout_seconds=WAIT)
    eternia.connect()
    try:
        return eternia.hello(token=ROOT_TOKEN, client="eternia-computer", call_attach=far_install)
    finally:
        eternia.close()


def test_an_attach_to_a_device_that_refused_an_unbound_pairing_reads_that_refusal(tmp_path, monkeypatch):
    """Mutation: answer None from ``PairCalls._far_refusal`` -> the attach reads ``reverse_lane_absent``, red."""

    monkeypatch.setattr(dialer_module, "_BACKOFF_FIRST", 0.05)
    monkeypatch.setattr(dialer_module, "_BACKOFF_MAX", 0.2)
    near, far, gone = (_Engine(tmp_path / f"{name}-root", name) for name in ("near", "far", "gone"))
    try:
        near.pair_unbound_on(far)
        near.pair_on(gone)
        near.calls.dial(near.way_to(far))
        gone.gateway.close()
        near.calls.dial(near.way_to(gone))
        _until(lambda: all(d["last_failure"] for d in near.calls.status()["dialing"]), what="both dials refused")
        refused = _attach(near, far.install)
        unreachable = _attach(near, gone.install)
    finally:
        for engine in (near, far, gone):
            engine.close()
    assert (refused["event"], refused["reason"]) == ("hello_rejected", "device_account_unbound"), refused
    assert (unreachable["event"], unreachable["reason"]) == ("hello_rejected", "reverse_lane_absent"), unreachable


# ── Allow access: a change closes your devices' lanes on a call, never the call ──
# Hermes row ``RT-FU-TURNING-ALLOW-ACCESS-OFF-OR-ON-REACHES-YOUR-DEVICES-ON-THE-CALL-AT-ONCE``.


class _ServeSession:
    """The slice of a serve session ``drop_session_remote_callers`` reads: its listeners and its lanes."""

    def __init__(self, engine: _Engine) -> None:
        self.lane_lock = threading.Lock()
        self.socket_server = engine.loopback
        self.gateway_server = engine.gateway
        self.reverse_lanes = engine.lanes


def _lane_ids(call: PairCall) -> set[str]:
    return {lane["lane"] for lane in call.describe()["lanes"]}


def _access_change_on(engine: _Engine) -> int:
    from agent_runtime.devices.gateway_access import drop_session_remote_callers
    from agent_runtime.serve_methods import remote_connection

    return drop_session_remote_callers(_ServeSession(engine), "access_changed", remote=remote_connection)


def test_an_access_change_closes_a_devices_lane_on_a_call(pair):
    """Mutation: skip ``calls.drop_lane_callers`` in ``drop_session_remote_callers`` (walk only the two
    listeners again) -> the device's lane on the call stays open and keeps being answered, red."""

    low, high = pair
    low.calls.dial(low.way_to(high))
    _one_shared_call(low, high)
    call, client = low.lane_client(high)
    assert client.request("test.who", timeout=WAIT)["result"]["served_by"] == high.name
    assert _access_change_on(high) == 1
    _until(lambda: client.lane_id not in _lane_ids(call), what="the device's lane closed on its side")
    assert client.request("test.who", timeout=2.0)["ok"] is False


def test_the_call_stays_up_after_an_access_change(pair):
    """Mutation: close each call in ``PairCalls.drop_lane_callers`` instead of its lanes -> the call closes
    and the device's next lane is never answered on it, red."""

    low, high = pair
    low.calls.dial(low.way_to(high))
    shared = _one_shared_call(low, high)
    call, client = low.lane_client(high)
    assert _access_change_on(high) == 1
    _until(lambda: client.lane_id not in _lane_ids(call), what="the device's lane closed")
    time.sleep(0.3)
    assert shared.is_open and high.call_to(low).is_open
    # The device says hello again on a new lane of the same call, and is answered.
    again_call, again = low.lane_client(high)
    assert again_call.call_id == shared.call_id
    assert again.request("test.who", timeout=WAIT)["result"]["served_by"] == high.name


@pytest.mark.parametrize("opener", ["the device", "the computer that is off"])
def test_a_call_that_stays_up_lets_no_device_use_a_computer_whose_access_is_off(pair, opener):
    """Whichever side opened the call, every verb of chat, reading and files is refused ``access_off`` on it.

    Mutation: answer ``None`` first in ``serve_methods.authorization._access_arm`` -> each verb is answered by tier, red."""

    device, computer = pair
    near, far = (device, computer) if opener == "the device" else (computer, device)
    near.calls.dial(near.way_to(far))
    assert _one_shared_call(device, computer).dialer_install == near.install
    _call, before = device.lane_client(computer)
    assert "access_off" not in json.dumps(before.request("runtime.health", timeout=WAIT))
    off = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "off", "method": "runtime.gateway.access.set",
                                    "params": {"allow": False}}, serve_rpc.RpcContext(caller=STDIO_OWNER))
    assert off["result"]["access"] is False, off
    # The lane it already had, before it is closed, and a new one.
    _call, again = device.lane_client(computer)
    for lane in (before, again):
        for method in ("runtime.health", "runtime.persona.chat.rule.set", "runtime.persona.chat.get", "runtime.agent.directory",
                       "runtime.media.get", "runtime.agent.files.tree", "runtime.lens.subscribe", "peer.agent_chat.execute"):
            answer = lane.request(method, {}, timeout=WAIT)
            assert answer["error"]["data"]["reason"] == "access_off", (method, answer)
    assert computer.call_to(device).is_open


def test_a_device_on_a_call_hears_that_the_computer_is_ending_and_opens_no_new_lane(pair):
    """Mutation: skip ``admitter.broadcast`` in ``PairCalls.broadcast`` -> the device waits on a runtime that has gone,
    red; skip ``begin_drain`` there -> its next lane is admitted, red."""

    low, high = pair
    low.calls.dial(low.way_to(high))
    _one_shared_call(low, high)
    call, client = low.lane_client(high)
    high.calls.begin_drain()
    assert high.calls.broadcast({"event": "draining"}) == 1
    assert client.next_frame(WAIT) == {"event": "draining"}
    late = call.client(call.open_lane())
    refused = lane_device_hello(late, call=call, device_id=low.credentials[high.name].device_id,
                                token=low.credentials[high.name].token)
    assert refused is None or refused.get("event") != "hello_ok", refused


def test_an_access_change_before_any_lane_builds_no_admitter(pair):
    """Mutation: build the admitter through ``PairCalls.admitter()`` in ``drop_lane_callers`` -> one is
    built though no lane ever opened, red."""

    _low, high = pair
    assert _access_change_on(high) == 0
    assert high.calls._admitter is None


# ── through a real serve: the phone dials, the computer's Eternia rides a lane ──


def test_a_computers_eternia_uses_the_phones_engine_on_a_lane_of_the_call_the_phone_opened(phone, tmp_path):
    from agent_runtime.install_roots import ensure_install_identity as identity

    computer = _Engine(tmp_path / "computer-root", "computer")
    try:
        code = mint_pairing_code(computer.root, name="phone", client_scope="d" * 64)
        device = redeem_pairing_code(computer.root, code.code, **hello_fields())
        machine = install_address()["machine_id"]
        credential = grants.grant_computer(_phone_root(), phone_account_scope=lambda: "d" * 64, computer_install_id=computer.install,
                                           pairing_device_id=device.device_id, level=grants.GRANT_ACCOUNT,
                                           computer_machine_id=machine)
        answer = phone.rpc("runtime.gateway.call.dial", {
            "install_id": computer.install, "host": "127.0.0.1", "port": computer.port,
            "cert_fingerprint": computer.fingerprint, "machine_id": machine,
            "device_id": device.device_id, "token": device.token})
        assert answer.get("result") == {"far_install": computer.install}, answer
        phone_install = identity(_phone_root()).install_id
        call = _until(lambda: computer.calls.registry.get(phone_install), what="the phone's call")
        assert call.far_device_id == device.device_id and not call.outbound
        eternia = ServeSocketClient("127.0.0.1", computer.loopback_port, timeout_seconds=WAIT)
        eternia.connect()
        try:
            attached = eternia.hello(token=ROOT_TOKEN, client="eternia-computer", call_attach=phone_install)
            assert attached["event"] == "call_attached" and attached["call"] == call.call_id, attached
            hello_ok = lane_hello(eternia, computer_id=credential.computer_id, token=credential.token,
                                          lane_id=attached["lane_id"], client="eternia-computer")
            assert hello_ok is not None and hello_ok.get("event") == "hello_ok", hello_ok
            assert hello_ok["transport"] == "gateway"
            assert "result" in _rpc(eternia, "runtime.health")
        finally:
            eternia.close()
        calls = phone.rpc("runtime.gateway.call.calls")["result"]["calls"]
        assert [(c["call"], c["far"]["install_id"], c["outbound"]) for c in calls] == [
            (call.call_id, computer.install, True)]
    finally:
        phone.rpc("runtime.gateway.call.hangup")
        computer.close()


# ── the phone's call door ────────────────────────────────────────────────────


class _DoorClient(ServeSocketClient):
    """The phone's Eternia on its engine's call door: the reference client over a socket FILE.

    The hello's proof binds port ``0`` (``CALL_DOOR_FILENAME``'s note): there is no port.
    """

    def __init__(self, path: Path) -> None:
        super().__init__("call-door", 0, timeout_seconds=WAIT)
        self._door = path

    def connect(self) -> None:
        from agent_runtime.serve import MAX_SERVE_FRAME_BYTES
        from agent_runtime.serve import _LineReader

        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(WAIT)
        sock.connect(str(self._door))
        self._sock = sock
        self._reader = _LineReader(sock, max_line_bytes=MAX_SERVE_FRAME_BYTES)


@pytest.fixture
def door_folder():
    """The folder the host names for the call door (``call_door_dir``): a phone's app folder."""

    import shutil
    import tempfile

    folder = Path(tempfile.mkdtemp(prefix="hd-", dir="/tmp"))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def embedded_phone(door_folder, tmp_path, monkeypatch):
    """The phone: the real serve loop under the embedded shell, as ``EmbeddedServe`` runs it.

    Its store root as deep as a phone's account store root
    (``/data/user/0/<app>/files/agent-data/hermes-namespaces/acct-<16 hex>/agent-runtime``): a
    door joined to it would pass AF_UNIX's 108-byte path limit.
    """

    from agent_runtime.serve_process import serve_loop
    from agent_runtime.serve_process.shell import EmbeddedShell

    deep = tmp_path / ("p" * max(1, 120 - len(str(tmp_path)))) / "agent-runtime"
    deep.mkdir(parents=True)
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(deep))
    pipe, sink = _Pipe(), _Sink()
    thread = threading.Thread(
        target=serve_loop, args=(pipe, sink),
        kwargs={"dispatch": lambda argv: 0, "liveness_pump_interval_seconds": 60.0, "shell": EmbeddedShell(),
                "call_door_dir": door_folder},
        name="embedded-phone-serve-under-test", daemon=True,
    )
    thread.start()
    ready = sink.wait_for(lambda f: f.get("event") == "ready")
    try:
        yield _Phone(pipe, sink), ready
    finally:
        pipe.close()
        thread.join(WAIT)


def _door(folder: Path) -> Path:
    from agent_runtime.serve.socket.serve_socket import server as server_module

    return server_module.call_door_path(folder)


def _root_token() -> str:
    from agent_runtime.serve import read_token

    token = read_token(_phone_root())
    assert token, "the embedded serve minted no root token"
    return token


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="the call door is a unix socket file")
def test_the_phones_eternia_reaches_its_computer_through_the_call_door_on_the_call_the_phone_opened(
        embedded_phone, door_folder, tmp_path):
    phone, _ready = embedded_phone
    computer = _Engine(tmp_path / "computer-root", "computer")
    try:
        code = mint_pairing_code(computer.root, name="phone", client_scope="d" * 64)
        device = redeem_pairing_code(computer.root, code.code, **hello_fields())
        answer = phone.rpc("runtime.gateway.call.dial", {
            "install_id": computer.install, "host": "127.0.0.1", "port": computer.port,
            "cert_fingerprint": computer.fingerprint, "machine_id": install_address()["machine_id"],
            "device_id": device.device_id, "token": device.token})
        assert answer.get("result") == {"far_install": computer.install}, answer
        _until(lambda: phone.rpc("runtime.gateway.call.calls")["result"]["calls"], what="the phone's call up")
        eternia = _DoorClient(_door(door_folder))
        eternia.connect()
        try:
            attached = eternia.hello(token=_root_token(), client="eternia-phone", call_attach=computer.install)
            assert attached is not None and attached["event"] == "call_attached", attached
            # Every byte from here is the computer's: its lane admitter's challenge, over the call.
            challenge = eternia.read_frame()
            assert challenge is not None and challenge["event"] == "server_hello", challenge
            from agent_runtime.devices.serve_gateway_auth.proof import call_lane_proof

            eternia.send({"op": "hello", "client": "eternia-phone", "device_id": device.device_id,
                          **hello_fields(),
                          "proof": call_lane_proof(device.token, challenge["nonce"], call_id=attached["call"],
                                                   lane_id=attached["lane_id"], device_id=device.device_id)})
            hello_ok = eternia.read_frame()
            assert hello_ok is not None and hello_ok.get("event") == "hello_ok", hello_ok
            assert _rpc(eternia, "test.where")["result"] == {"served_by": "computer",
                                                             "caller_device": device.device_id}
        finally:
            eternia.close()
        # One call between them, the one the phone opened: the door added no second connection.
        calls = phone.rpc("runtime.gateway.call.calls")["result"]["calls"]
        assert [(c["far"]["install_id"], c["outbound"]) for c in calls] == [(computer.install, True)]
    finally:
        phone.rpc("runtime.gateway.call.hangup")
        computer.close()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="the call door is a unix socket file")
def test_the_phones_greeting_names_its_call_door(embedded_phone, door_folder):
    _phone, ready = embedded_phone
    assert ready["socket"]["outcome"] == "listening", ready["socket"]
    assert ready["socket"]["path"] == str(_door(door_folder))
    assert _door(door_folder).exists()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="the call door is a unix socket file")
def test_the_call_door_binds_when_the_store_root_is_deeper_than_an_af_unix_path_holds(embedded_phone, door_folder):
    from agent_runtime.serve.socket.serve_socket import server as server_module

    _phone, ready = embedded_phone
    assert len(str(server_module.call_door_path(_phone_root()))) > 107  # the phone's real shape
    assert ready["socket"]["outcome"] == "listening", ready["socket"]
    assert Path(ready["socket"]["path"]).parent == door_folder


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="the call door is a unix socket file")
def test_a_hello_without_the_roots_proof_is_refused_on_the_call_door(embedded_phone, door_folder):
    eternia = _DoorClient(_door(door_folder))
    eternia.connect()
    try:
        refused = eternia.hello(token="not-" + _root_token(), client="another-app")
        assert refused is not None and refused["event"] == "hello_rejected", refused
        assert refused["reason"] == "bad_proof"
    finally:
        eternia.close()
    # Positive control: the root's proof is admitted on the same door.
    eternia = _DoorClient(_door(door_folder))
    eternia.connect()
    try:
        admitted = eternia.hello(token=_root_token(), client="eternia-phone")
        assert admitted is not None and admitted["event"] == "hello_ok", admitted
    finally:
        eternia.close()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="the call door is a unix socket file")
def test_an_ordinary_method_line_on_the_call_door_is_refused(embedded_phone, door_folder):
    eternia = _DoorClient(_door(door_folder))
    eternia.connect()
    try:
        admitted = eternia.hello(token=_root_token(), client="eternia-phone")
        assert admitted is not None and admitted["event"] == "hello_ok", admitted
        refused = _rpc(eternia, "runtime.health")
        assert "result" not in refused and refused["error"] == "call_door_calls_only", refused
    finally:
        eternia.close()
    # Positive control: the same method on the phone's own lane (the embedded link) is answered.
    phone, _ready = embedded_phone
    assert "result" in phone.rpc("runtime.health")
