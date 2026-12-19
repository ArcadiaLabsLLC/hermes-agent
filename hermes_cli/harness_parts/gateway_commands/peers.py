"""``peers list`` and ``peers revoke``.
"""

from __future__ import annotations

from agent_runtime.install_roots import attach_root_observability
from hermes_cli.harness_support import _list_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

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
    from agent_runtime.install_roots import paths

    rows = peer_directory_rows(paths.store_root())
    envelope = attach_root_observability(_list_envelope("gateway_peer", rows))
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def cmd_gateway_peers_revoke(args) -> int:
    """``harness gateway peers revoke <peer_install_id>`` — refuse it from here on (``gateway_peers_revoke``).

    One-sided and on the next handshake; the peer is told first when it answers (``--no-announce`` skips
    that, ``--dry-run`` previews the row and sends nothing).
    """

    from agent_runtime.devices import GatewayVerbRefused, gateway_peers_revoke

    try:
        envelope = gateway_peers_revoke(
            peer_install_id=getattr(args, "peer_install_id", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            no_announce=bool(getattr(args, "no_announce", False)),
        )
    except GatewayVerbRefused as refused:
        return render_refusal(refused, args=args)
    emit_envelope(envelope, args=args, default_output="json")
    return 0
