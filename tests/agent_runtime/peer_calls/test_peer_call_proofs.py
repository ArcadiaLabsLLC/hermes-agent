"""Security: every peer-call hello climbs the device proof ladder (``devices.check_proof``) and a wrong proof is refused.

Row ``RT-END-PEER-CALLS-KEEP-ONE-PROOF-LADDER-AND-ONE-FOREIGN-CREDENTIAL-LIST``. The three ladders: a granted
computer's hello over a reverse lane (``grants.verify_lane_proof``) and on the phone's listener
(``grants.verify_dial_proof``), and a paired device's hello on a pair call's lane (``calls._device_on_lane``).
Mutation: answer the grant (``grants._proved_grant``) or admit the device (``calls._device_on_lane``) without the
ladder's ``ok``; every ``wrong`` case is admitted.
"""

from __future__ import annotations

import pytest

from agent_runtime.devices import (
    call_lane_proof, device_verifier, grant_dial_proof_from_verifier, reverse_proof_from_verifier,
)
from agent_runtime.devices.hello_address import hello_fields
from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
from agent_runtime.install_roots import roots
from agent_runtime.peer_calls import grants
from agent_runtime.peer_calls.pair_call.calls import LaneBinding, call_lane_authenticator
from agent_runtime.peer_calls.pair_call.envelope import Endpoint

SCOPE = "d" * 64
NONCE = "n" * 32


def _granted(root):
    credential = grants.grant_computer(root, computer_install_id="install-far", pairing_device_id="dev-far",
                                       computer_machine_id=hello_fields()["machine_id"],
                                       phone_account_scope=lambda: SCOPE)
    return credential.computer_id, device_verifier(credential.token)


def _lane(root, right: bool) -> bool:
    computer_id, verifier = _granted(root)
    proof = reverse_proof_from_verifier(verifier, NONCE, lane_id="a" * 32 if right else "b" * 32, device_id=computer_id)
    return grants.verify_lane_proof(root, computer_id, proof, NONCE, lane_id="a" * 32) is not None


def _dial(root, right: bool) -> bool:
    computer_id, verifier = _granted(root)
    proof = grant_dial_proof_from_verifier(verifier, NONCE, port=4242 if right else 4243, computer_id=computer_id)
    return grants.verify_dial_proof(root, computer_id, proof, NONCE, port=4242) is not None


def _call(root, right: bool) -> bool:
    address = hello_fields()
    device = redeem_pairing_code(root, mint_pairing_code(root, name="phone", client_scope=SCOPE).code, **address)
    binding = LaneBinding("call-1", "lane-1", Endpoint(address["machine_id"], address["namespace"], "install-far"))
    proof = call_lane_proof(device.token, NONCE, call_id="call-1", lane_id="lane-1" if right else "lane-2",
                            device_id=device.device_id)
    hello = {"op": "hello", "device_id": device.device_id, "proof": proof, **address}
    return call_lane_authenticator(root)(hello, NONCE, binding).ok


@pytest.mark.parametrize("ladder", [_lane, _dial, _call], ids=["reverse-lane", "listener", "pair-call-lane"])
def test_each_peer_call_hello_admits_its_own_proof_and_refuses_another(ladder):
    root = roots.store_root()
    assert ladder(root, right=True) is True
    assert ladder(root, right=False) is False
