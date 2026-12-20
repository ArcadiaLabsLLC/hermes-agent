"""The two hellos only Eternia sends, written as wire frames for the tests that play Eternia."""

from __future__ import annotations

from agent_runtime.devices import hello_fields, reverse_lane_proof
from agent_runtime.serve import HELLO_CONTRACT_VERSION


def pair_hello(connection, *, pairing_code: str, client: str) -> dict | None:
    """Redeem a pairing code over *connection*: the code is the credential for this one hello."""

    connection._challenge(HELLO_CONTRACT_VERSION)
    connection.send({"op": "hello", "client": client, "client_build": None,
                     "pairing_code": str(pairing_code).strip().upper(), **hello_fields()})
    return connection.read_frame()


def lane_hello(connection, *, computer_id: str, token: str, lane_id: str, client: str) -> dict | None:
    """A granted computer's hello to a phone's engine, its proof bound to the reverse lane's id."""

    nonce = connection._challenge_nonce(HELLO_CONTRACT_VERSION)
    connection.send({"op": "hello", "client": client, "client_build": None, "device_id": computer_id,
                     **hello_fields(),
                     "proof": reverse_lane_proof(token, nonce, lane_id=lane_id, device_id=computer_id)})
    return connection.read_frame()
