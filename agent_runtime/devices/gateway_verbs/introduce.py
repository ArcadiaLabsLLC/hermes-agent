"""``harness gateway introduce`` / ``runtime.gateway.introduce`` (S2): two existing mints, one envelope for a
launcher to post as a backend grant.
"""

from __future__ import annotations

import json
from typing import Any

from ..gateway_endpoints import SOURCE_LIVE, SOURCE_UNKNOWN, ReadSocketOwner, listener_endpoint
from ..hello_address import install_address
from .refusals import (
    GRANT_PAYLOAD_MAX_BYTES,
    LISTENER_OFF_SENTENCE,
    gateway_dial_target,
    gateway_install_and_certificate,
    parse_correlation,
    refused,
    store_refusal,
)

__layer__ = "lanes"


def gateway_introduce(
    *,
    read_owner: ReadSocketOwner,
    for_install: Any = None,
    for_device: Any = None,
    for_machine: Any = None,
    note: Any = None,
    correlation: Any = None,
    client_scope: Any = None,
) -> dict[str, Any]:
    """One envelope a launcher can post as a grant (``gateway_introduction``); a refusal is raised.

    **A COMPOSITION, not a third ceremony.** It calls ``mint_peer_code`` and
    ``mint_pairing_code`` — the same two functions ``peers pair`` and ``pair``
    call, under the same lockout, the same pending cap and the same ten-minute
    TTL — and answers their two codes in one object shaped the way the backend's
    fulfil endpoint wants it (S1 packet §4.1). Nothing is stored that those two
    verbs do not store, and there is no new credential kind. What is new is the
    scoping: both halves are minted FOR a named requester, and the peer half is
    genuinely refused to anybody else (``gateway_peers.redeem_peer_code``).

    **Why it refuses when the listener is off, where ``peers pair`` prints a
    note.** ``peers pair``'s consumer is a human who can read a note, shrug, and
    go turn the listener on. This verb's consumer is a machine: a launcher posts
    the envelope to the backend, the requester reads it once and dials, and the
    dial fails against a door that was never open. A note in that chain is a
    string nobody renders. So an ``unknown`` endpoint is ``runtime_unavailable``
    (family 7, retryable — the identical command succeeds after a restart), with
    ``peers pair``'s own sentence, and a ``config`` endpoint is ALLOWED with a
    note, because "the serve has not booted yet" is a real and recoverable
    ordering rather than a lane that is off.

    **Two mints, not one atomic pair.** The pending cap
    (``MAX_PENDING_CODES = 3``, counted across both ceremonies) can legitimately
    refuse the second half after the first has been written, and holding one
    lock across both would not change that — it would only make the refusal
    arrive with a half-built envelope and no way to report which half failed.
    So each mint is its own atomic write, and the first half refused refuses the
    verb with its own family.

    **The codes appear exactly here.** In ``peer.peer_code`` / ``device.code``
    and inside the two payload strings, once. Never in an event,
    never in a row, never in a log line — the codes discipline
    (``gateway_pairing_codes``), unchanged, and the reason its ten-minute TTL is
    allowed to be short.
    """

    from agent_runtime.install_roots import attach_root_observability
    from agent_runtime.vocabulary import object_envelope

    introduction = Introduce(
        read_owner=read_owner,
        for_install_id=str(for_install or "").strip(),
        for_device_id=str(for_device or "").strip(),
        for_machine_id=str(for_machine or "").strip(),
        note=note,
        client_scope=str(client_scope or "").strip() or None,
    )
    introduction.flags()
    introduction.correlation = parse_correlation(correlation)
    row = introduction.build()
    return attach_root_observability(object_envelope("gateway_introduction", row))


class Introduce:
    """One ``gateway introduce`` run, as the phases its comment map named.

    ``flags -> correlation -> identity -> endpoint -> mint_halves ->
    grant_payload -> row``. A phase that refuses raises
    :class:`~.refusals.GatewayVerbRefused`.
    """

    def __init__(self, *, read_owner: ReadSocketOwner, for_install_id: str, for_device_id: str, for_machine_id: str,
                 note: Any, client_scope: str | None = None) -> None:
        from agent_runtime.install_roots import roots

        self.root = roots.store_root()
        self.read_owner = read_owner
        self.for_install_id = for_install_id
        self.for_device_id = for_device_id
        self.for_machine_id = for_machine_id
        self.note = note
        self.client_scope = client_scope
        self.correlation: str | None = None
        self.peer_block: dict[str, Any] | None = None
        self.device_block: dict[str, Any] | None = None
        self.refusals: list[dict[str, str]] = []
        self.first_refusal = None

    def build(self) -> dict[str, Any]:
        """``identity -> endpoint -> mint_halves -> grant_payload -> row``."""

        self.identity()
        self.endpoint()
        self.mint_halves()
        self.grant_payload()
        return self.row()

    def flags(self) -> None:
        from ..hello_address import clean_machine_id

        if self.for_machine_id and clean_machine_id(self.for_machine_id) is None:
            raise refused(
                "invalid_payload",
                "invalid_machine_id",
                "--for-machine must be a hermes machine id (mach_…), as the requester's account record names it.",
            )
        if self.client_scope is not None:
            from agent_runtime.chats import ConversationOwnerError, client_scope

            try:
                client_scope(self.client_scope)
            except ConversationOwnerError:
                raise refused(
                    "invalid_payload",
                    "invalid_client_scope",
                    "--client-scope must be the launcher's account digest: 64 lowercase hex characters.",
                ) from None
        if self.for_device_id and self.client_scope is None:
            # Before either mint, so the peer half never burns a pending code for an introduction the
            # device half would refuse (``mint_pairing_code``: every code binds an account).
            raise refused(
                "invalid_payload",
                "client_scope_required",
                "--for-device needs --client-scope: a device code is bound to the account it pairs for.",
            )
        if self.for_install_id or self.for_device_id:
            return
        # At least one, never both required: a PHONE has no install id (the
        # device half is all there is to mint for it), and an install being
        # re-introduced after a rebuild may have no account device row yet. The
        # parent plan's "both that apply" is exactly this.
        raise refused(
            "invalid_payload",
            "no_requester",
            (
                "gateway introduce needs at least one of --for-install (another "
                "hermes install, which gets the peer half) or --for-device (an "
                "account device, which gets the device half). With neither there "
                "is nobody to scope the codes to, and an unscoped code is what "
                "`harness gateway pair` and `peers pair` already mint."
            ),
        )

    def identity(self) -> None:
        self.install, self.certificate = gateway_install_and_certificate()

    def endpoint(self) -> None:
        self.listener = listener_endpoint(self.read_owner(self.root), expected_pin=self.certificate.fingerprint)
        if self.listener["source"] == SOURCE_UNKNOWN:
            raise refused("runtime_unavailable", "gateway_listener_off", LISTENER_OFF_SENTENCE)
        dial, self.endpoints = gateway_dial_target(self.root, self.listener)
        # R-D1: the DIAL host, not ``endpoint["host"]``. This is the line S4's
        # hardware attempt died on — a wildcard bind put ``0.0.0.0`` here, the
        # far install dialled it, and the receipt said ``runtime_unavailable``.
        self.dial_host = dial[0] if dial else None
        self.dial_port = dial[1] if dial else None

    def _payload(self, code_key: str, code: str) -> str:
        """One half's payload. Both halves name the SAME address: one
        introduction is one machine, and two halves that named different
        addresses would be an introduction to two different places."""

        return json.dumps(
            {
                "host": self.dial_host,
                "port": self.dial_port,
                "endpoints": self.endpoints,
                "install_id": self.install.install_id,
                # This install's machine: the redeemer checks the far ``hello_ok`` names it.
                "machine_id": install_address().get("machine_id"),
                "cert_fingerprint": self.certificate.fingerprint,
                code_key: code,
            },
            separators=(",", ":"),
            sort_keys=True,
        )

    def mint_halves(self) -> None:
        """Two mints, not one atomic pair — see the verb's docstring."""

        from ..serve_gateway_auth import pairing_store_path

        for wanted, mint in (
            (self.for_install_id, self._mint_peer_half),
            (self.for_device_id, self._mint_device_half),
        ):
            if wanted:
                mint()
        if self.first_refusal is not None:
            # The first refusal's family, not a generic one: a pending cap, a
            # lockout and a store this machine cannot write are three different
            # next moves, and the exit code is how a launcher tells them apart
            # without parsing prose. Both halves mint into ``pairing.json`` —
            # one file, one cap, one lockout across the two ceremonies — so one
            # path answers for whichever half refused first.
            raise store_refusal(self.first_refusal, store_path=pairing_store_path(self.root))

    def _refused_half(self, half: str, refusal) -> None:
        self.refusals.append({"half": half, "reason": refusal.reason})
        self.first_refusal = self.first_refusal or refusal

    def _mint_peer_half(self) -> None:
        from ..gateway_peers import mint_peer_code
        from ..serve_gateway_auth import CREDENTIAL_TTL_SECONDS_INTRODUCED, StoreRefusal

        minted = mint_peer_code(
            self.root,
            note=self.note,
            credential_ttl_seconds=CREDENTIAL_TTL_SECONDS_INTRODUCED,
            for_install_id=self.for_install_id,
            for_machine_id=self.for_machine_id or None,
            account_device_id=self.for_device_id or None,
            correlation=self.correlation,
        )
        if isinstance(minted, StoreRefusal):
            self._refused_half("peer", minted)
            return
        self.peer_block = {
            "peer_code": minted.code,
            "expires_in_seconds": minted.expires_in_seconds(),
            "join_payload": self._payload("peer_code", minted.code),
        }

    def _mint_device_half(self) -> None:
        from ..serve_gateway_auth import CREDENTIAL_TTL_SECONDS_INTRODUCED, StoreRefusal, mint_pairing_code

        minted = mint_pairing_code(
            self.root,
            name=self.note,
            credential_ttl_seconds=CREDENTIAL_TTL_SECONDS_INTRODUCED,
            for_device_id=self.for_device_id,
            for_install_id=self.for_install_id or None,
            for_machine_id=self.for_machine_id or None,
            correlation=self.correlation,
            client_scope=self.client_scope,
        )
        if isinstance(minted, StoreRefusal):
            self._refused_half("device", minted)
            return
        self.device_block = {
            "code": minted.code,
            "tier": minted.tier,
            "expires_in_seconds": minted.expires_in_seconds(),
            "qr_payload": self._payload("code", minted.code),
        }

    def grant_payload(self) -> None:
        # **One writer of the backend's shape.** The launcher POSTs this object
        # verbatim; building it here rather than letting the launcher assemble it
        # from the envelope's other keys is what keeps "what fulfil receives" a
        # decision this repo made once. Its key set is ``GRANT_PAYLOAD_KEYS``.
        self.grant = {
            "peer_join_payload": (self.peer_block or {}).get("join_payload"),
            "device_pair_payload": (self.device_block or {}).get("qr_payload"),
            "install_id": self.install.install_id,
            "endpoints": self.endpoints,
            "cert_fingerprint": self.certificate.fingerprint,
            "correlation": self.correlation,
        }
        size = len(json.dumps(self.grant, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        if size <= GRANT_PAYLOAD_MAX_BYTES:
            return
        # Unreachable at four endpoints and two ~200-byte payloads; asserted
        # anyway because the alternative is discovering the ceiling as an opaque
        # 400 from a service this process cannot see.
        raise refused(
            "invalid_payload",
            "grant_payload_too_large",
            (
                f"the grant payload is {size} bytes and "
                f"the backend accepts {GRANT_PAYLOAD_MAX_BYTES}. Reduce the "
                "advertised endpoints (plugins.entries.eternia-harness.settings.remote_gateway_listen can name one "
                "interface instead of a wildcard)."
            ),
        )

    def row(self) -> dict[str, Any]:
        from ..gateway_capabilities import GATEWAY_CAPABILITIES
        from ..serve_gateway_auth import CREDENTIAL_TTL_SECONDS_INTRODUCED

        row = {
            "install_id": self.install.install_id,
            "display_name": self.install.display_name,
            "cert_fingerprint": self.certificate.fingerprint,
            "endpoints": self.endpoints,
            "endpoints_source": self.listener["source"],
            "capabilities": list(GATEWAY_CAPABILITIES),
            "correlation": self.correlation,
            "for_install_id": self.for_install_id or None,
            "for_device_id": self.for_device_id or None,
            "for_machine_id": self.for_machine_id or None,
            "credential_ttl_seconds": CREDENTIAL_TTL_SECONDS_INTRODUCED,
            "peer": self.peer_block,
            "device": self.device_block,
            "grant_payload": self.grant,
        }
        if self.refusals:
            row["refusals"] = self.refusals
        if self.listener["source"] != SOURCE_LIVE:
            row["note_endpoint"] = (
                "no running serve advertised a gateway listener for this root, so "
                "the endpoint in these payloads is what the config says the NEXT "
                "boot will use. The codes are valid either way; a requester that "
                "dials before this root boots simply fails to connect."
            )
        return row
