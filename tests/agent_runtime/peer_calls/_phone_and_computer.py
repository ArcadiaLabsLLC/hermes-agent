"""A phone's real serve and a paired computer's two real listeners, for the tests of the call between them.

The PHONE is the real ``serve_loop`` (stdio only), so its dispatcher, its authorization and its greeting are the ones a
phone runs. The COMPUTER is its two real listeners (``ServeSocketServer``: loopback with a root token, gateway with
TLS and the device store) on their own store root, with the serve's hello hook; its owner's Eternia is a
``ServeSocketClient`` on the loopback lane. Real sockets, real TLS, a real pin, real HMAC proofs throughout.
"""

from __future__ import annotations

import json
import queue
import secrets
import threading
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import pytest

from agent_runtime.devices.gateway_tls import ensure_certificate, server_ssl_context
from agent_runtime.devices.hello_address import hello_fields, install_address
from agent_runtime.devices.serve_gateway_auth import (
    DeviceCredential,
    PairingCode,
    mint_pairing_code,
    redeem_pairing_code,
)
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.peer_calls import authenticate_hello, grants
from agent_runtime.peer_calls.reverse_lane.lanes import ReverseLanes, handoff
from agent_runtime.serve import ServeSocketClient, ServeSocketServer
from agent_runtime.serve_process import serve_loop
from agent_runtime.vocabulary import REASON_SCOPE_DENIED
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.serve_hellos import lane_hello

WAIT = 20.0
ROOT_TOKEN = "computer-root-token-" + "a" * 40


# ── the phone: the real serve loop, over its pipe ────────────────────────────


class _Pipe:
    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()

    def __iter__(self):
        return self

    def __next__(self) -> str:
        item = self._queue.get()
        if item is None:
            raise StopIteration
        return item

    def send(self, message: dict) -> None:
        self._queue.put(json.dumps(message) + "\n")

    def close(self) -> None:
        self._queue.put(None)


class _Sink:
    def __init__(self) -> None:
        self._parts: list[str] = []
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:
            self._parts.append(text)
        return len(text)

    def flush(self) -> None:
        return None

    def frames(self) -> list[dict]:
        with self._lock:
            text = "".join(self._parts)
        rows = []
        for line in text.splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def wait_for(self, predicate, timeout: float = WAIT) -> dict:
        return wait_for(lambda: next((frame for frame in self.frames() if predicate(frame)), None), timeout,
                        what="a matching frame")


class _Phone:
    def __init__(self, pipe: _Pipe, sink: _Sink) -> None:
        self.pipe, self.sink = pipe, sink
        self._ids = 0

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self._ids += 1
        rid = f"phone-{self._ids}"
        self.pipe.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        return self.sink.wait_for(lambda f: f.get("id") == rid and ("result" in f or "error" in f))


@pytest.fixture
def phone(monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HEAD_HOME", str(tmp_path / "phone-home"))
    pipe, sink = _Pipe(), _Sink()
    thread = threading.Thread(
        target=serve_loop, args=(pipe, sink),
        kwargs={"dispatch": lambda argv: 0, "phone_account_scope": lambda: "d" * 64,
                "liveness_pump_interval_seconds": 60.0},
        name="phone-serve-under-test", daemon=True,
    )
    thread.start()
    sink.wait_for(lambda f: f.get("event") == "ready")
    try:
        yield _Phone(pipe, sink)
    finally:
        pipe.close()
        thread.join(WAIT)


def _phone_root() -> Path:
    from agent_runtime.install_roots import roots

    return roots.store_root()


# ── the computer: its two listeners and the serve's hello hook ──────────────


class _Computer:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.install = ensure_install_identity(root).install_id
        certificate = ensure_certificate(root)
        assert certificate.ok
        self.fingerprint = certificate.fingerprint
        self.lanes = ReverseLanes(root)
        hook = lambda admitter, connection, reader, message: handoff(
            self.lanes, admitter, connection, reader, message)
        common = dict(boot_id="computer-boot", dispatch_line=lambda line, c: None, may_send_pictures=lambda c: False,
                      hello_payload=lambda message, c: {"event": "hello_ok", "transport": c.transport,
                                                        "install": install_address()},
                      handoff=hook, reject_penalty_seconds=0.0)
        self.gateway = ServeSocketServer(
            root, token_provider=lambda: None, authenticator=partial(authenticate_hello, root),
            ssl_context=server_ssl_context(root), host="127.0.0.1", transport_name="gateway", **common)
        self.loopback = ServeSocketServer(root, token_provider=lambda: ROOT_TOKEN, host="127.0.0.1", **common)
        self.gateway_port = self.gateway.bind()
        self.loopback_port = self.loopback.bind()
        self.gateway.start_accepting()
        self.loopback.start_accepting()

    def pair_phone(self) -> DeviceCredential:
        code = mint_pairing_code(self.root, name="phone", client_scope="d" * 64)
        assert isinstance(code, PairingCode)
        credential = redeem_pairing_code(self.root, code.code, **hello_fields())
        assert isinstance(credential, DeviceCredential)
        return credential

    def close(self) -> None:
        self.lanes.close()
        self.gateway.close()
        self.loopback.close()

    def attach(self, phone_install: str) -> tuple[ServeSocketClient, dict | None]:
        """The owner's Eternia on a new lane of the call with the phone: its client and the hook's answer."""

        client = ServeSocketClient("127.0.0.1", self.loopback_port, timeout_seconds=WAIT)
        client.connect()
        return client, client.hello(token=ROOT_TOKEN, client="eternia-computer", call_attach=phone_install)


@pytest.fixture
def computer(tmp_path):
    computer = _Computer(tmp_path / "computer-root")
    try:
        yield computer
    finally:
        computer.close()


def _rpc(client: ServeSocketClient, method: str, params: dict | None = None) -> dict:
    rid = f"c-{secrets.token_hex(4)}"
    client.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
    for _ in range(200):
        frame = client.read_frame()
        if frame is None:
            raise AssertionError(f"the lane closed before a reply to {method}")
        if frame.get("id") == rid and ("result" in frame or "error" in frame):
            return frame
    raise AssertionError(f"no reply to {method}")


def _way(computer: _Computer, device: DeviceCredential, **extra) -> dict:
    """``runtime.gateway.call.dial``'s params: the phone's way to *computer*."""

    return {"install_id": computer.install, "host": "127.0.0.1", "port": computer.gateway_port,
            "cert_fingerprint": computer.fingerprint, "machine_id": install_address()["machine_id"],
            "device_id": device.device_id, "token": device.token, **extra}


@contextmanager
def _called(phone: _Phone, computer: _Computer):
    """The phone grants the computer and calls it; yields the owner's client on a lane of that call, before its hello."""

    device = computer.pair_phone()
    credential = grants.grant_computer(_phone_root(), phone_account_scope=lambda: "d" * 64,
                                       computer_install_id=computer.install, pairing_device_id=device.device_id,
                                       computer_machine_id=install_address()["machine_id"])
    answer = phone.rpc("runtime.gateway.call.dial", _way(computer, device))
    assert answer.get("result") == {"far_install": computer.install}, answer
    phone_install = ensure_install_identity(_phone_root()).install_id
    wait_for(lambda: computer.lanes.calls.registry.get(phone_install), WAIT, interval=0.02, what="the phone's call")
    client, attached = computer.attach(phone_install)
    try:
        assert attached is not None and attached["event"] == "call_attached", attached
        yield client, attached, device, credential
    finally:
        client.close()
        phone.rpc("runtime.gateway.call.hangup")


@contextmanager
def _driven(phone: _Phone, computer: _Computer):
    """:func:`_called`, and the computer's hello on its lane; yields its client on the phone."""

    with _called(phone, computer) as (client, attached, device, credential):
        reply = lane_hello(client, computer_id=credential.computer_id, token=credential.token,
                           lane_id=attached["lane_id"], client="eternia-computer")
        assert reply is not None and reply.get("event") == "hello_ok", reply
        yield client, reply, device, credential


def _scope_denied(frame: dict) -> bool:
    error = frame.get("error") or {}
    return "result" not in frame and (error.get("data") or {}).get("reason") == REASON_SCOPE_DENIED
