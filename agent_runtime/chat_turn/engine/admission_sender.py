"""Who an admission on the session owner proves sent it. The policy door, a message's origin and the settling of lost
automation all ask here. Also a send's whole address (:func:`operator_origin`)."""

from __future__ import annotations

__layer__ = "policy"
__all__ = ["operator_origin", "principal_caller"]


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


def operator_origin(installation, account, session_id, turn_id, request_id):
    """The stream token is lossy. Only the complete execution address identifies a send."""
    from agent_runtime.vocabulary import HEX_DIGITS, safe_assignment_text, safe_assignment_token

    if (not all(isinstance(part, str) and part and part == part.strip()
                for part in (installation, account, session_id, turn_id, request_id))
            or len(account) != 64 or not set(account) <= HEX_DIGITS
            or request_id != safe_assignment_text(request_id, limit=200)
            or turn_id != safe_assignment_token(request_id)):
        return None
    return {"install_id": installation, "client_scope": account, "channel": "operator",
            "session_id": session_id, "turn_id": turn_id, "turn_request_id": request_id}
