"""``runtime.gateway.attach``: the sessions-only session owner of this runtime root, and one host ticket to dial it.

Chats run on upstream's session authority (``/api/ws``, ``hermes-gateway-v1``). One owner serves a runtime root
and every persona in it. This starts it through upstream's own ensure (idle exit, no messaging platform, no cron
ticker; the owner ends itself once no client, ticket or work is left), then mints a host-scoped ticket from its
control socket: one socket may run every persona of the root, and the other root's url refuses the ticket.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

__layer__ = "lanes"
__all__ = ["SessionOwnerUnavailable", "attach_session_owner"]

#: Upstream's single-use ticket lives 30 s (``gateway.control_socket``); the mint answers the token alone.
TICKET_EXPIRES_IN_SECONDS = 30


class SessionOwnerUnavailable(RuntimeError):
    """No owner to dial: ``state`` and ``reason`` are upstream's bounded verdict words, ``detail`` its repair hint."""

    def __init__(self, state: str, reason: str, detail: str | None = None):
        super().__init__(f"gateway {state}: {reason}")
        self.state, self.reason, self.detail = state, reason, detail


def attach_session_owner(home: Path) -> dict[str, Any]:
    """Ensure the sessions-only owner serving ``home`` and answer its url, protocol, a fresh host ticket and endpoint.

    Idempotent: a running owner is attached to unchanged. Raises :class:`SessionOwnerUnavailable` when no owner
    is attachable or its ticket cannot be minted.
    """
    from hermes_cli.gateway_client import GATEWAY_WS_PROTOCOL, gateway_ws_target
    from hermes_cli.gateway_lock_repair import lock_decision
    from hermes_cli.gateway_runtime import (attachable, ensure_gateway_runtime, gateway_profile_home,
                                           run_elsewhere_verdict)
    from hermes_cli.gateway_runtime_attach import TicketUnavailable, mint_ticket

    if (found := run_elsewhere_verdict(home)) is None:  # as given: resolving may lead out of the root
        with lock_decision(home):
            owner_home = gateway_profile_home(home)
            found = ensure_gateway_runtime(owner_home, idle_exit=True, sessions_only=True)
    if not attachable(found):
        raise SessionOwnerUnavailable(found.state, found.reason_code or "not_ready", found.detail)
    endpoint = found.endpoint
    try:
        ticket = mint_ticket(owner_home, endpoint, scope="host")
    except TicketUnavailable as exc:
        raise SessionOwnerUnavailable("inaccessible", "ticket_unavailable", exc.detail or exc.reason) from exc
    url, _ = gateway_ws_target(endpoint, ticket)
    return {
        "url": url,
        "protocol": GATEWAY_WS_PROTOCOL,
        "ticket": ticket,
        "expires_in": TICKET_EXPIRES_IN_SECONDS,
        "endpoint": {
            "control_home": endpoint.control_home,
            "profile_id": endpoint.profile_id,
            "instance_id": endpoint.instance_id,
            "authority_epoch": endpoint.authority_epoch,
            "sessions_only": endpoint.sessions_only,
        },
    }
