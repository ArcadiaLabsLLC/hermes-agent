"""The gateway hello's credential kinds, as a table (program rule 12).

FOUR hellos reach the gateway lane's authenticator and this module is the only
place that tells them apart: a device credential, a device pairing code, a peer
credential and a peer join code. :func:`credential_kind` classifies a frame by
which FIELD it names — and refuses a frame that names more than one, which is
where Stage 6's "device-tier and peer-tier credentials are never
interchangeable" is enforced at the frame level — and :data:`CREDENTIAL_KINDS`
maps each :class:`CredentialKind` to the one function that verifies it. The
classifier is the table's only key source, so a fifth credential is one enum
member and one table row, never a fifth ``if``.

Every failure of any kind — no id, unknown id, revoked row, wrong proof, wrong
code, wrong ceremony — comes back as the SAME ``bad_proof`` rejection, so a
caller that has proven nothing cannot enumerate which device ids or which paired
installs exist by watching the reason change. The runtime's own log keeps the
distinction; the wire does not.

Lives beside ``serve_gateway_auth`` rather than inside it only because that
module is at the size ceiling (its own split is lane R3's); the store calls it
makes are that module's and ``gateway_peers``'.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Any, Callable, Final, Mapping

__layer__ = "lanes"

__all__ = [
    "CREDENTIAL_KINDS",
    "CredentialKind",
    "admitted_device",
    "authenticate_hello",
    "credential_kind",
]


class CredentialKind(StrEnum):
    """Which credential field a gateway hello names — the field name itself."""

    PAIRING_CODE = "pairing_code"
    PEER_CODE = "peer_code"
    PEER_INSTALL_ID = "peer_install_id"
    DEVICE_ID = "device_id"


#: The ONE pair that is not two credentials: a peer JOIN frame carries the code
#: (the credential) and the install id (the name being claimed under it).
_PEER_JOIN_FRAME: Final[tuple[CredentialKind, ...]] = (
    CredentialKind.PEER_CODE,
    CredentialKind.PEER_INSTALL_ID,
)


def credential_kind(message: dict[str, Any]) -> CredentialKind | None:
    """Which ONE credential this hello names, or ``None`` for zero or many.

    A counting rule rather than a precedence rule on purpose. A precedence — "a
    code beats an id", "a peer beats a device" — answers a malformed frame by
    picking a winner, and every such rule is one refactor away from picking the
    more privileged one. Counting cannot be got wrong in that direction: two
    credentials is a refusal, and the refusal looks exactly like every other
    credential failure on this lane.

    The ONE pair that is not two credentials is spelled out rather than hidden
    (:data:`_PEER_JOIN_FRAME`). Writing that as an explicit allowance keeps the
    counting rule intact for every other combination, including the one an
    attacker would actually try — a peer id beside a device id, or a device code
    beside a peer code. Enumeration order is the enum's, which is the order the
    fields were always reported in.
    """

    named = tuple(
        kind
        for kind in CredentialKind
        if isinstance(message.get(kind.value), str) and str(message.get(kind.value)).strip()
    )
    if named == _PEER_JOIN_FRAME:
        return CredentialKind.PEER_CODE
    return named[0] if len(named) == 1 else None


def _bad_proof(detail: str | None = None) -> Any:
    from agent_runtime.serve import REJECT_BAD_PROOF
    from agent_runtime.serve import HelloAuthOutcome

    return HelloAuthOutcome(ok=False, reject_reason=REJECT_BAD_PROOF, refusal_detail=detail)


def _redeem_address_refusal(message: dict[str, Any]) -> str | None:
    """A redeeming hello's address, before the code is spent: a machine id of hermes' shape, then
    this serve's namespace. Which machine the code was minted FOR is the redeem's own check."""

    from agent_runtime.devices import (
        HELLO_MACHINE_ID,
        HELLO_MACHINE_MISMATCH,
        HELLO_NAMESPACE,
        HELLO_NAMESPACE_MISMATCH,
        clean_machine_id,
        own_namespace,
    )

    if clean_machine_id(message.get(HELLO_MACHINE_ID)) is None:
        return HELLO_MACHINE_MISMATCH
    if message.get(HELLO_NAMESPACE) != own_namespace():
        return HELLO_NAMESPACE_MISMATCH
    return None


def _store_refusal_detail(outcome: Any) -> str | None:
    from agent_runtime.devices import HELLO_MACHINE_MISMATCH, HELLO_NAMESPACE_MISMATCH

    reason = getattr(outcome, "reason", None)
    return reason if reason in (HELLO_MACHINE_MISMATCH, HELLO_NAMESPACE_MISMATCH) else None


def _channel_switch_off(kind: str) -> bool:
    """RT-EXTERNAL-GATEWAY-SWITCH-GATE: a channel credential only while the switch names us."""

    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL
    from agent_runtime.messaging import external_access_on

    return kind == DEVICE_KIND_CHANNEL and not external_access_on()


def _external_access_off() -> Any:
    from agent_runtime.serve import HelloAuthOutcome
    from agent_runtime.serve import REJECT_EXTERNAL_ACCESS_OFF

    return HelloAuthOutcome(ok=False, reject_reason=REJECT_EXTERNAL_ACCESS_OFF)


def admitted_device(row: Any, *, issued_token: str | None = None) -> Any:
    """THE one way a paired device's row becomes an admitted hello, on every arm that admits a device:
    this listener's proof and pairing-code arms and a pair call's lane (``pair_call.calls``).

    ``row`` is the verified ``DeviceRecord`` or the just-minted ``DeviceCredential`` (``issued_token``
    rides that one's ``hello_ok``). A row whose pairing bound no account, a person's device or a
    channel alike, is refused ``device_account_unbound`` (row
    ``RT-PKG-A-DEVICE-PAIRED-WITHOUT-AN-ACCOUNT-IS-REFUSED-ON-EVERY-HELLO-AND-A-BOUND-DEVICES-STRICT-CALLS-ANSWER``;
    owner 2026-12-12, "refused, safe security practice, in practice thats not a state that should even
    occur"); ``conversation_owner.checked_client_scope`` refuses its every call the same reason. Every
    caller reaches here only after the credential proved itself, so only a holder learns the reason.
    """

    from agent_runtime.serve import HelloAuthOutcome
    from agent_runtime.serve import REJECT_DEVICE_ACCOUNT_UNBOUND

    # MUTATION: drop this refusal and test_device_hello_account's unbound redeem and lane tests are admitted.
    if row.client_scope is None:
        return HelloAuthOutcome(ok=False, reject_reason=REJECT_DEVICE_ACCOUNT_UNBOUND)
    return HelloAuthOutcome(
        ok=True,
        device_id=row.device_id,
        device_tier=row.tier,
        device_kind=row.kind,
        bound_instances=row.bound_instances,
        issued_token=issued_token,
        # The ROW's machine, never the frame's (it equals the frame's only because it was checked).
        machine_id=row.machine_id,
    )


def _redeem_device_pairing_code(store_root: Any, message: dict[str, Any], nonce: str, port: int) -> Any:
    """A phone that has just been shown eight characters on the operator's terminal.

    The store redeems them under all of ``gateway/pairing.py``'s discipline (TTL,
    pending cap, lockout, constant-time compare) and the connection is admitted as
    the device it just created, with the minted token riding the ``hello_ok`` it
    was going to send anyway. Safe in one round trip because the link is already
    TLS with a fingerprint handed over out of band, the code is one-shot, and a
    failed redemption is the same ``bad_proof`` charged to the same limiter.
    """

    from agent_runtime.devices import DeviceCredential, redeem_pairing_code

    # The machine and namespace are checked INSIDE the redeem, after the code matched and before
    # anything is minted: only the pending entry says whether it is a channel's, which proves none.
    outcome = redeem_pairing_code(
        store_root,
        message.get("pairing_code"),
        device_name=message.get("client")
        if isinstance(message.get("client"), str)
        else None,
        machine_id=message.get("machine_id"),
        namespace=message.get("namespace"),
    )
    if not isinstance(outcome, DeviceCredential):
        return _bad_proof(_store_refusal_detail(outcome))
    admitted = (_external_access_off() if _channel_switch_off(outcome.kind)
                else admitted_device(outcome, issued_token=outcome.token))
    if not admitted.ok:
        # The code is spent and the row it minted cannot connect (the switch is off, or it bound no
        # account): revoked in the same breath, so no live credential exists that nobody holds; the
        # owner re-pairs once the switch is on, the device through its account.
        from agent_runtime.devices import revoke_device

        revoke_device(store_root, outcome.device_id)
    return admitted


def _redeem_peer_join_code(store_root: Any, message: dict[str, Any], nonce: str, port: int) -> Any:
    """The peer join (Stage 6): the device ceremony's three properties, plus one.

    It is the only arm that WRITES facts the other side asserted — the joining
    install's name, its endpoints, its certificate fingerprint — bounded and
    cleaned by ``gateway_peers`` before they land, and safe to keep because the
    code was minted seconds earlier by a human at THIS machine.
    """

    from agent_runtime.devices import PeerCredential, note_dial_result, redeem_peer_code
    from agent_runtime.serve import HelloAuthOutcome

    address = _redeem_address_refusal(message)
    if address is not None:
        # Before the code is read: a peer of yours is in your namespace, on a machine it names.
        return _bad_proof(address)
    # The joining install must NAME itself in the same frame: the edge
    # is symmetric, so a row keyed by nothing would be a peer this
    # install could never dial back and could never recognise again.
    outcome = redeem_peer_code(
        store_root,
        message.get("peer_code"),
        peer_install_id=str(message.get("peer_install_id") or ""),
        display_name=message.get("peer_display_name")
        or message.get("client"),
        endpoints=message.get("peer_endpoints"),
        cert_fingerprint=message.get("peer_cert_fingerprint"),
        machine_id=message.get("machine_id"),
    )
    if not isinstance(outcome, PeerCredential):
        return _bad_proof(_store_refusal_detail(outcome))
    # R-D16, this side of the ceremony. The joining install just
    # completed a TLS handshake against this listener and proved a code
    # a human minted here seconds ago — the same evidence the
    # ``peer_install_id`` arm turns into ``reachable`` through
    # ``cache_peer_hello``. Without this the MINTING side's cache stayed
    # at whatever a past dial left, so an edge both stores had just
    # written read as unusable on one of them.
    #
    # Outside ``redeem_peer_code``'s own lock rather than inside it:
    # ``_store_lock`` is not reentrant (``locks._file_lock``), so a
    # cache touch taken within that span would spend its ten-second
    # budget contending with the write it is describing and then give up
    # silently.
    note_dial_result(store_root, outcome.peer_install_id, ok=True)
    return HelloAuthOutcome(
        ok=True,
        peer_install_id=outcome.peer_install_id,
        issued_peer_secret=outcome.secret,
        # S2: whatever the mint decided, carried straight through. The
        # store computed it at redemption; this function neither derives
        # nor defaults one, so the two ends of the edge hold one value.
        issued_peer_secret_expires_at=outcome.expires_at,
        machine_id=outcome.machine_id,
    )


def _verify_peer_proof(store_root: Any, message: dict[str, Any], nonce: str, port: int) -> Any:
    """A paired install: an HMAC keyed by the shared verifier, bound to the port."""

    from agent_runtime.devices import (
        cache_peer_hello,
        lookup_peer,
        note_peer_seen,
        note_peer_store_read,
        verify_peer_proof,
    )
    from agent_runtime.devices import hello_address_refusal
    from agent_runtime.serve import HelloAuthOutcome

    # S2c (R-S2-8). The revision read that makes an EXTERNAL write
    # visible, taken on a read this lane was making anyway. The serve is
    # the process that notices because it is the one that reads
    # repeatedly; a fresh CLI process seeds on its first read and emits
    # nothing, having no baseline to claim a change against.
    note_peer_store_read(store_root)
    row = lookup_peer(store_root, message.get("peer_install_id"))
    if row is not None:
        # Address order: the row's machine, then this namespace, and only then the proof.
        address = hello_address_refusal(message, row_machine_id=row.machine_id)
        if address is not None:
            return _bad_proof(address)
    peer = verify_peer_proof(
        store_root,
        message.get("peer_install_id"),
        message.get("proof"),
        nonce,
        port=port,
    )
    if not peer.ok or peer.record is None:
        return _bad_proof()
    note_peer_seen(store_root, peer.record.peer_install_id)
    # …and the three OPTIONAL facts the hello may carry about itself,
    # after the proof and never before it: these are assertions by a
    # party that has now authenticated, and writing them for a caller
    # that had not would let an unpaired stranger grow this file.
    cache_peer_hello(
        store_root,
        peer.record.peer_install_id,
        display_name=message.get("peer_display_name"),
        endpoints=message.get("peer_endpoints"),
        cert_fingerprint=message.get("peer_cert_fingerprint"),
    )
    return HelloAuthOutcome(
        ok=True, peer_install_id=peer.record.peer_install_id, machine_id=peer.record.machine_id
    )


def _verify_device_proof(store_root: Any, message: dict[str, Any], nonce: str, port: int) -> Any:
    """A paired device: an HMAC keyed by its own token's digest, bound to the port."""

    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL
    from agent_runtime.devices import hello_address_refusal
    from agent_runtime.devices import lookup_device, note_device_seen, verify_device_proof

    row = lookup_device(store_root, message.get("device_id"))
    # MUTATION: run this check after `verify_device_proof` and
    # test_a_device_hello_from_another_machine_is_refused_before_its_proof sees the proof spy called.
    if row is not None and row.kind != DEVICE_KIND_CHANNEL:
        # Address order (machine, namespace, then the proof), before anything else is read. A
        # channel is the owner's external gateway, no device of yours: it proves no machine.
        address = hello_address_refusal(message, row_machine_id=row.machine_id)
        if address is not None:
            return _bad_proof(address)
    auth = verify_device_proof(
        store_root,
        message.get("device_id"),
        message.get("proof"),
        nonce,
        port=port,
    )
    if not auth.ok or auth.record is None:
        return _bad_proof()
    # After the proof, never before it (the revocation arm's anti-probing order): only a holder
    # of the credential learns the switch is off.
    if _channel_switch_off(auth.record.kind):
        return _external_access_off()
    # After the proof too: a device (or channel) whose pairing bound no account is told so, and only it.
    admitted = admitted_device(auth.record)
    if admitted.ok:
        note_device_seen(store_root, auth.record.device_id)
    return admitted


#: One verifier per credential kind, frozen. ``credential_kind`` is its only
#: key source; :func:`_guard_credential_table` fails the import when an enum
#: member has no row.
CREDENTIAL_KINDS: Final[Mapping[CredentialKind, Callable[[Any, dict[str, Any], str, int], Any]]] = (
    MappingProxyType(
        {
            CredentialKind.PAIRING_CODE: _redeem_device_pairing_code,
            CredentialKind.PEER_CODE: _redeem_peer_join_code,
            CredentialKind.PEER_INSTALL_ID: _verify_peer_proof,
            CredentialKind.DEVICE_ID: _verify_device_proof,
        }
    )
)


def authenticate_hello(store_root: Any, message: dict[str, Any], nonce: str, port: int) -> Any:
    """The gateway lane's ``authenticator`` seam: classify, then verify by table."""

    kind = credential_kind(message)
    if kind is None:
        # Zero credentials named, or more than one. A handshake with two
        # credentials in it is exactly where a downgrade lives, and the
        # server must not get to pick which one it liked.
        return _bad_proof()
    from agent_runtime.agents import account_said_to_be_out

    # A code is spent by its proof, so it is not tried while the account is not signed in here; nor is that said to a
    # caller who has proved nothing.
    if kind in (CredentialKind.PAIRING_CODE, CredentialKind.PEER_CODE) and account_said_to_be_out():
        return _bad_proof()
    return CREDENTIAL_KINDS[kind](store_root, message, nonce, port)


def _guard_credential_table() -> None:
    missing = set(CredentialKind) - set(CREDENTIAL_KINDS)
    if missing:
        raise RuntimeError(f"gateway credential kinds with no verifier: {sorted(missing)}")


_guard_credential_table()
