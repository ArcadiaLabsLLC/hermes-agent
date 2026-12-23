"""``peers join``: the devices door's ``gateway_peers_join``, dialled through the transport and printed."""

from __future__ import annotations

from hermes_cli.harness_parts.operation_result import emit_envelope

from .refusals import render_refusal

__layer__ = "lanes"


def cmd_gateway_peers_join(args) -> int:
    """``harness gateway peers join <payload|code>`` — redeem, and record BOTH halves (``gateway_peers_join``).

    The verb's own flags are read HERE: ``test_every_stage42_global_flag_is_honored`` walks the handler
    for the reads.
    """

    from agent_runtime.devices import GatewayVerbRefused, gateway_peers_join
    from agent_runtime.serve import peer_join_hello, read_socket_owner

    try:
        envelope = gateway_peers_join(
            payload=getattr(args, "payload", None),
            dial_hello=peer_join_hello,
            read_owner=read_socket_owner,
            expect_fingerprint=getattr(args, "expect_fingerprint", None),
            correlation=getattr(args, "correlation", None),
            account_device_id=getattr(args, "account_device_id", None),
            host=getattr(args, "host", None),
            port=getattr(args, "port", None),
            fingerprint=getattr(args, "fingerprint", None),
            timeout=getattr(args, "timeout", None),
        )
    except GatewayVerbRefused as refused:
        return render_refusal(refused, args=args)
    emit_envelope(envelope, args=args, default_output="json")
    return 0
