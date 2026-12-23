"""The serve package's routing tables (god-file program rule 12), pinned at RUNTIME.

Three vocabularies became data in lane H4, each with one reader:

* ``handle_message.OP_HANDLERS`` — the op table; its keys are ``OPS`` (what
  ``ops_manifest`` advertises) plus the handshake word ``hello``.
* ``serve_gateway_credentials.CREDENTIAL_KINDS`` — the gateway hello's four
  credential kinds; ``credential_kind`` is its only key source.
* ``end_reason.EndReason`` — the closed set of words a runtime writes for why it
  ended; both signal tables map into it.

Each table also has an import-time guard. The guard tests below are POSITIVE
controls: they plant the drift the guard exists for and watch it raise, so a
guard that stopped comparing anything would red here rather than stay green.
"""

from __future__ import annotations

import pytest

from agent_runtime.peer_calls import serve_gateway_credentials as credentials
from agent_runtime.peer_calls.serve_gateway_credentials import CREDENTIAL_KINDS, CredentialKind, credential_kind
from agent_runtime.serve_process import handle_message
from agent_runtime.serve_process.constants import HELLO_OP, OPS
from agent_runtime.serve_process.manifest import ops_manifest


def test_the_op_table_is_the_advertised_vocabulary_plus_the_handshake():
    assert set(handle_message.OP_HANDLERS) == {*OPS, HELLO_OP}
    advertised = set(ops_manifest(transport="stdio")["ops"])
    assert advertised == set(OPS)
    assert HELLO_OP not in advertised


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"pairing_code": "ABCD-1234"}, CredentialKind.PAIRING_CODE),
        ({"peer_code": "c", "peer_install_id": "i"}, CredentialKind.PEER_CODE),
        ({"peer_install_id": "i"}, CredentialKind.PEER_INSTALL_ID),
        ({"device_id": "d"}, CredentialKind.DEVICE_ID),
        ({}, None),
        ({"device_id": "d", "peer_install_id": "i"}, None),
        ({"pairing_code": "p", "peer_code": "c"}, None),
        ({"device_id": "   "}, None),
    ],
)
def test_a_hello_names_exactly_one_credential_or_none(message, expected):
    assert credential_kind(message) == expected


def test_every_credential_kind_has_exactly_one_verifier():
    assert set(CREDENTIAL_KINDS) == set(CredentialKind)
    assert len(set(CREDENTIAL_KINDS.values())) == len(CredentialKind)


def test_the_credential_guard_reds_a_kind_with_no_verifier(monkeypatch):
    """Positive control: an enum member with no table row must fail the guard."""

    credentials._guard_credential_table()
    drifted = dict(CREDENTIAL_KINDS)
    drifted.pop(CredentialKind.DEVICE_ID)
    monkeypatch.setattr(credentials, "CREDENTIAL_KINDS", drifted)
    with pytest.raises(RuntimeError, match="device_id"):
        credentials._guard_credential_table()
