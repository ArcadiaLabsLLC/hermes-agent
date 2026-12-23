"""``peers list`` and ``peers revoke``.
"""

from __future__ import annotations

from agent_runtime.install_roots import attach_root_observability
from agent_runtime.vocabulary import list_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

from .on_serve import run_on_serve
from .refusals import render_refusal

__layer__ = "lanes"


def cmd_gateway_peers_list(args) -> int:
    """``harness gateway peers list`` — every paired install, revoked included.

    Revoked rows are SHOWN, for ``devices list``'s reason: a list that hid them
    would make "never paired" and "thrown out" the same answer, and the second is
    the one an operator auditing a decommissioned machine needs. The credential
    has no field here and none on ``PeerRecord`` either.
    """

    from agent_runtime.devices import peer_directory_rows
    from agent_runtime.install_roots import roots

    rows = peer_directory_rows(roots.store_root())
    envelope = attach_root_observability(list_envelope("gateway_peer", rows))
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def cmd_gateway_peers_revoke(args) -> int:
    """``harness gateway peers revoke <peer_install_id>`` — refuse it from here on (``gateway_peers_revoke``).

    One-sided, and its open lines close with it, so the running Hermes runs this when there is one
    (``run_on_serve``); the peer is told first when it answers (``--no-announce`` skips
    that, ``--dry-run`` previews the row and sends nothing).
    """

    from agent_runtime.devices import GatewayVerbRefused, gateway_peers_revoke

    served = None
    if not bool(getattr(args, "dry_run", False)):
        quiet = ["--no-announce"] if bool(getattr(args, "no_announce", False)) else []
        served = run_on_serve(["peers", "revoke", str(getattr(args, "peer_install_id", "") or ""), *quiet], args=args)
        if served.code is not None:
            return served.code
    try:
        envelope = gateway_peers_revoke(
            peer_install_id=getattr(args, "peer_install_id", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            no_announce=bool(getattr(args, "no_announce", False)),
        )
    except GatewayVerbRefused as refused:
        return render_refusal(refused, args=args)
    if served is not None:
        envelope["takes_effect"] = served.takes_effect
    emit_envelope(envelope, args=args, default_output="json")
    return 0
