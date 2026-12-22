"""Who an admission on the session owner proves sent it. The policy door, a message's origin and the settling of lost
automation all ask here."""

from __future__ import annotations

__layer__ = "policy"
__all__ = ["principal_caller"]


def principal_caller(principal):
    """The caller an admission's principal proves. Upstream counts a dashboard sign-in as the host owner
    (``gateway.owner_identity``)."""
    from gateway.owner_identity import host_owner_subject
    from gateway.session_identity import parse_authenticated_subject

    from agent_runtime.vocabulary import (AGENT_CALLER, AGENT_SUBJECT_PROVIDER, CALLER_DEVICE, DEVICE_KIND_DEVICE,
                                          DEVICE_SUBJECT_PROVIDER, LENS_CALLER, LENS_SUBJECT_PROVIDER, LOCAL_CONSOLE,
                                          TIER_CONSOLE, TRANSPORT_GATEWAY, UNKNOWN_CALLER, RpcCaller)

    if principal == host_owner_subject():
        return LOCAL_CONSOLE
    provider, _issuer, user = parse_authenticated_subject(principal) or ("", "", "")
    if provider == LENS_SUBJECT_PROVIDER:
        return LENS_CALLER
    if provider == AGENT_SUBJECT_PROVIDER:
        return AGENT_CALLER
    if provider == DEVICE_SUBJECT_PROVIDER:
        return RpcCaller(kind=CALLER_DEVICE, transport=TRANSPORT_GATEWAY, device_tier=TIER_CONSOLE,
                         device_kind=DEVICE_KIND_DEVICE, client_scope=user)
    return UNKNOWN_CALLER
