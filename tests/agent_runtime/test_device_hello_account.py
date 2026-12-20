"""A device paired without an account is turned away however it connects; a bound device's strict calls answer.

Row ``RT-PKG-A-DEVICE-PAIRED-WITHOUT-AN-ACCOUNT-IS-REFUSED-ON-EVERY-HELLO-AND-A-BOUND-DEVICES-STRICT-CALLS-ANSWER``
(owner 2026-12-12, "refused, safe security practice, in practice thats not a state that should even occur").
Every hello arm that admits a device goes through ``peer_calls.serve_gateway_credentials.admitted_device``:
the gateway listener's pairing-code redeem (seen live admitting an unbound device) and a pair call's lane.
A strict method registered ``takes_client_scope=False`` is never handed a device's checked scope, so a bound
device's ``runtime.work.running.scoped`` answers (seen live refused ``-32602``).
"""

from __future__ import annotations

from agent_runtime.devices import call_lane_proof, lookup_device, read_devices
from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth import (
    mint_pairing_code,
    read_pairing,
    redeem_pairing_code,
    store_lock,
    write_pairing,
)
from agent_runtime.install_roots import roots
from agent_runtime.peer_calls.pair_call.calls import LaneBinding, call_lane_authenticator
from agent_runtime.peer_calls.pair_call.envelope import Endpoint
from tests.agent_runtime.test_serve_gateway_lane import (  # noqa: F401
    ServeSocketClient,
    WAIT,
    _rpc,
    device_client,
    gateway_on,
    running_serve,
)
from tests.agent_runtime.serve_hellos import pair_hello

SCOPE = "d" * 64


def _unbound_code(root, name: str):
    """A pending code naming no account. None is minted any more (``pairing._account_scope_refusal``);
    one left from before that rule is written by hand, and the hello still refuses it."""
    code = mint_pairing_code(root, name=name, client_scope=SCOPE)
    with store_lock(root):
        state = read_pairing(root)
        del state["pending"][code.request_id]["client_scope"]
        write_pairing(root, state)
    return code


def _pair_hello(handle, code: str) -> dict:
    connection = ServeSocketClient("127.0.0.1", handle.gateway_port, timeout_seconds=WAIT, tls=True,
                                   cert_fingerprint=handle.fingerprint)
    connection.connect()
    try:
        return pair_hello(connection, pairing_code=code, client="phone")
    finally:
        connection.close()


def test_a_code_that_bound_no_account_is_refused_at_its_redeeming_hello_and_its_row_revoked(gateway_on):
    """Kill-mutation: drop the ``client_scope is None`` refusal in ``admitted_device`` -> hello_ok, red."""
    root = roots.store_root()
    unbound = _unbound_code(root, "old phone")
    bound = mint_pairing_code(root, name="phone", client_scope=SCOPE)
    with running_serve() as handle:
        refused = _pair_hello(handle, unbound.code)
        admitted = _pair_hello(handle, bound.code)
    assert (refused["event"], refused["reason"]) == ("hello_rejected", "device_account_unbound"), refused
    assert "paired" not in refused
    assert admitted["event"] == "hello_ok", admitted
    rows = [lookup_device(root, row_id) for row_id in read_devices(root)]
    assert {row.client_scope: row.revoked for row in rows} == {None: True, SCOPE: False}


def test_a_device_that_bound_no_account_is_refused_on_a_pair_calls_lane():
    """Kill-mutation: answer ``_device_on_lane`` with its own ``HelloAuthOutcome(ok=True, ...)`` instead of
    ``admitted_device`` -> the unbound device is admitted on the lane, red."""
    root = roots.store_root()
    address = hello_fields()
    far = Endpoint(address["machine_id"], address["namespace"], "install-far")
    binding = LaneBinding("call-1", "lane-1", far)
    authenticate = call_lane_authenticator(root)

    def lane_hello(credential) -> object:
        proof = call_lane_proof(credential.token, "nonce-1", call_id="call-1", lane_id="lane-1",
                                device_id=credential.device_id)
        return authenticate({"op": "hello", "device_id": credential.device_id, "proof": proof, **address},
                            "nonce-1", binding)

    unbound = redeem_pairing_code(root, _unbound_code(root, "old phone").code, **address)
    bound = redeem_pairing_code(root, mint_pairing_code(root, name="phone", client_scope=SCOPE).code, **address)
    refused, admitted = lane_hello(unbound), lane_hello(bound)
    assert (refused.ok, refused.reject_reason) == (False, "device_account_unbound")
    assert (admitted.ok, admitted.device_id) == (True, bound.device_id)


def test_a_bound_devices_scoped_running_work_read_answers(gateway_on):
    """Kill-mutation: drop the registration check in ``dispatch._hears_client_scope`` (inject into every
    method publishing no params) -> refused -32602 invalid_parameters field client_scope, red."""
    root = roots.store_root()
    bound = redeem_pairing_code(root, mint_pairing_code(root, name="phone", client_scope=SCOPE).code,
                                **hello_fields())
    with running_serve() as handle:
        with device_client(handle, bound) as (connection, reply):
            assert reply["event"] == "hello_ok", reply
            answer = _rpc(connection, "runtime.work.running.scoped", {})
    assert "error" not in answer, answer
    assert "result" in answer
