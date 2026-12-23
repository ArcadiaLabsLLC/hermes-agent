"""``peers pair`` (Stage 6, the manual half) and ``introduce`` (S2, the devices door's
``gateway_introduce``, printed).
"""

from __future__ import annotations

import json

from agent_runtime.devices import install_address
from agent_runtime.devices import LISTENER_OFF_SENTENCE, SOURCE_CONFIG, SOURCE_LIVE, listener_endpoint
from agent_runtime.serve import read_socket_owner
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.vocabulary import object_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

from .refusals import (
    _dial_target,
    _install_and_certificate,
    render_refusal,
    store_refusal_error,
)

__layer__ = "lanes"


def cmd_gateway_peers_pair(args) -> int:
    """``harness gateway peers pair`` — mint a PEER code plus the join payload.

    Run on install A. The operator carries the payload (or the eight characters)
    to install B and runs ``peers join`` there. Nothing is written to
    ``peers.json`` by this verb: a code is an invitation, and an install that
    never redeems it leaves no row behind.

    R3's two halves from one mint, exactly as ``gateway pair`` does it — and the
    payload's code field is ``peer_code`` rather than ``code``, so a device
    payload pasted into ``peers join`` (or the reverse) is refused for its shape
    rather than half-parsed into the wrong ceremony.
    """

    from agent_runtime.install_roots import roots
    from agent_runtime.devices import mint_peer_code
    from agent_runtime.devices import StoreRefusal, pairing_store_path

    root = roots.store_root()
    resolved, code_or_error = _install_and_certificate(args)
    if resolved is None:
        return code_or_error
    identity, certificate = resolved

    # Before the mint, for ``gateway pair``'s reason: a refusal that had already
    # written a pending entry burns one of the operator's three.
    endpoint = listener_endpoint(read_socket_owner(root), expected_pin=certificate.fingerprint)
    dial, endpoints, failure = _dial_target(root, endpoint, args=args)
    if failure:
        return failure

    minted = mint_peer_code(root, note=getattr(args, "note", None))
    if isinstance(minted, StoreRefusal):
        # Into ``pairing.json``, the same file ``gateway pair`` mints into: one
        # store, one cap, one lockout across both ceremonies (R-D14).
        return store_refusal_error(minted, args=args, store_path=pairing_store_path(root))

    payload = {
        # R-D1 / R-D3, exactly as ``gateway pair`` writes them: a dialable first
        # candidate, the whole ordered list beside it, and never the bind.
        "host": dial[0] if dial else None,
        "port": dial[1] if dial else None,
        "endpoints": endpoints,
        "install_id": identity.install_id,
        "machine_id": install_address().get("machine_id"),
        "cert_fingerprint": certificate.fingerprint,
        "peer_code": minted.code,
    }
    row = {
        "peer_code": minted.code,
        "expires_in_seconds": minted.expires_in_seconds(),
        "note": minted.note,
        "install_id": identity.install_id,
        "display_name": identity.display_name,
        "cert_fingerprint": certificate.fingerprint,
        "endpoint": endpoint,
        # A STRING, not a nested object, for ``gateway pair``'s reason: what a QR
        # encodes is bytes, and handing the operator the exact bytes removes the
        # chance that two renderers serialise the same object differently and
        # only one of them scans.
        "join_payload": json.dumps(payload, separators=(",", ":"), sort_keys=True),
        # Said out loud on the mint, because this is the half an operator can get
        # wrong silently: a code that is never carried to the other machine pairs
        # nothing, and R5 is the reason there is no way around that.
        "next_step": (
            "run `harness gateway peers join <join_payload>` on the OTHER "
            "install. Both sides approve an edge; nothing here can pair on its "
            "own."
        ),
    }
    if endpoint["source"] != SOURCE_LIVE:
        row["note_endpoint"] = (
            "no running serve advertised a gateway listener for this root, so "
            "the endpoint in the payload is what the config says the NEXT boot "
            "will use. The joining install dials it — if nothing is listening "
            "there when they run `join`, the code is still valid and the join "
            "will simply fail to connect."
            if endpoint["source"] == SOURCE_CONFIG
            else LISTENER_OFF_SENTENCE + " The code is valid either way."
        )

    envelope = attach_root_observability(object_envelope("gateway_peer_pairing", row))
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def cmd_gateway_introduce(args) -> int:
    """``harness gateway introduce`` — one envelope a launcher can post as a grant (``gateway_introduce``).

    The verb's own flags are read HERE, in the handler: ``test_every_stage42_global_flag_is_honored``
    walks the handler for the reads.
    """

    from agent_runtime.devices import GatewayVerbRefused, gateway_introduce

    try:
        envelope = gateway_introduce(
            read_owner=read_socket_owner,
            for_install=getattr(args, "for_install", None),
            for_device=getattr(args, "for_device", None),
            for_machine=getattr(args, "for_machine", None),
            note=getattr(args, "note", None),
            correlation=getattr(args, "correlation", None),
            client_scope=getattr(args, "client_scope", None),
        )
    except GatewayVerbRefused as refused:
        return render_refusal(refused, args=args)
    emit_envelope(envelope, args=args, default_output="json")
    return 0
