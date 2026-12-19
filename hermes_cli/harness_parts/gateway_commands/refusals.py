"""The gateway verbs' refusal, rendered: ``GatewayVerbRefused`` as the harness error envelope, and the shared
preconditions (``StoreRefusal``, the dial target, this install's identity and certificate) in the shape the
CLI-only verbs (``pair``, ``devices revoke``, ``peers pair``) spend them.

The taxonomy, the sentences and the preconditions themselves are the devices feature's
(``agent_runtime.devices``, ``gateway_verbs/refusals``); this module only prints them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.devices import (
    GatewayVerbRefused,
    gateway_dial_target,
    gateway_install_and_certificate,
    store_refusal,
)
from hermes_cli.harness_parts.errors import ERROR_EXIT_CODES, error_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"


def render_refusal(refused: Any, *, args) -> int:
    """One ``GatewayVerbRefused`` as the harness error envelope ``emit_harness_error`` prints, and its exit code.

    The same envelope byte for byte: the family, the sentence, the hint for the family, the retryable flag, a
    fresh ``error_id``, the safe details (the raising condition's class name) and the store's ``reason`` when the
    verb named one (omitted otherwise, as ``emit_harness_error`` omits it).
    """

    envelope = error_envelope(
        refused.code,
        refused.message,
        retryable=refused.retryable,
        safe_details=dict(refused.safe_details),
    )
    cleaned = str(refused.reason or "").strip()
    if cleaned:
        envelope["error"]["reason"] = cleaned
    emit_envelope(envelope, args=args, default_output="json")
    return ERROR_EXIT_CODES.get(refused.code, 1)


def store_refusal_error(refusal: Any, *, args, store_path: Any = None) -> int:
    """One ``StoreRefusal`` as a harness error, with BOTH words on it (R-D6 / R-D14: ``store_refusal``)."""

    return render_refusal(store_refusal(refusal, store_path=store_path), args=args)


def _dial_target(store_root, endpoint: dict, *, args):
    """``(dial, endpoints, 0)`` or ``(None, [], exit_code)`` with the refusal already rendered
    (``gateway_dial_target``)."""

    try:
        dial, endpoints = gateway_dial_target(store_root, endpoint)
    except GatewayVerbRefused as refused:
        return None, [], render_refusal(refused, args=args)
    return dial, endpoints, 0


def _install_and_certificate(args):
    """``((identity, certificate), 0)`` or ``(None, exit_code)`` with the refusal already rendered
    (``gateway_install_and_certificate``)."""

    try:
        return gateway_install_and_certificate(), 0
    except GatewayVerbRefused as refused:
        return None, render_refusal(refused, args=args)
