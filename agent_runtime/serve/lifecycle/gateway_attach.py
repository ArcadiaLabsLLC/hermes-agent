"""``runtime.gateway.attach``: the sessions-only session owner of this runtime root, and one host ticket to dial it.

Chats run on upstream's session authority (``/api/ws``, ``hermes-gateway-v1``). One owner serves a runtime root
and every persona in it. This starts it through upstream's own ensure (idle exit, no messaging platform, no cron
ticker; the owner ends itself once no client, ticket or work is left), then mints a host-scoped ticket from its
control socket: one socket may run every persona of the root, and the other root's url refuses the ticket.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_runtime.serve.lifecycle.owner_change import OwnerRefused, current_owner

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

    Idempotent: a running owner of this version is attached to unchanged (``owner_change``). Raises :class:`SessionOwnerUnavailable` when no owner
    is attachable or its ticket cannot be minted.
    """
    from hermes_cli.gateway_client import GATEWAY_WS_PROTOCOL, gateway_ws_target

    endpoint, ticket = _host_ticket(home)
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


def dial_session_owner(home: Path, *, subject: str) -> Any:
    """An open socket to that owner acting for ``subject`` (``auth:v1:[provider, issuer, user]``), never for the
    machine's owner. Raises as :func:`attach_session_owner` does, or ``OSError``."""
    from hermes_cli.gateway_client import gateway_ws_target
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    url, protocols = gateway_ws_target(*_host_ticket(home, subject))
    try:
        # No client pings: a busy owner's loop can starve the pongs (``gateway_owner_keepalive``).
        return connect(url, subprotocols=protocols, max_size=None, compression=None, ping_interval=None)
    except WebSocketException as exc:
        raise SessionOwnerUnavailable("inaccessible", "dial_refused", type(exc).__name__) from exc


def _host_ticket(home: Path, subject: str | None = None) -> tuple[Any, str]:
    from hermes_cli.gateway_lock_repair import lock_decision
    from hermes_cli.gateway_runtime import attachable, gateway_profile_home, run_elsewhere_verdict
    from hermes_cli.gateway_runtime_attach import TicketUnavailable, mint_ticket
    from hermes_cli.gateway_runtime_discovery import DiscoveryError

    if (found := run_elsewhere_verdict(home)) is None:  # as given: resolving may lead out of the root
        with lock_decision(home):
            owner_home = gateway_profile_home(home)
            try:
                found = current_owner(owner_home)
            except OwnerRefused as exc:
                raise SessionOwnerUnavailable("draining", exc.reason, str(exc)) from exc
    if not attachable(found):
        raise SessionOwnerUnavailable(found.state, found.reason_code or "not_ready", found.detail)
    try:
        if subject is None:
            return found.endpoint, mint_ticket(owner_home, found.endpoint, scope="host")
        return found.endpoint, _ticket_for(owner_home, found.endpoint, subject)
    except TicketUnavailable as exc:
        raise SessionOwnerUnavailable("inaccessible", "ticket_unavailable", exc.detail or exc.reason) from exc
    except (DiscoveryError, OSError, ValueError) as exc:
        raise SessionOwnerUnavailable("inaccessible", "ticket_unavailable", type(exc).__name__) from exc


def _ticket_for(home: Path, endpoint: Any, subject: str) -> str:
    """The same mint for a named ``subject``, which upstream's public one does not take: asked of the owner's control
    socket, whose peer check (this machine's same user) stays the boundary."""
    from hermes_cli.gateway_client import private_control_query
    from hermes_cli.gateway_runtime import control_home_for

    params = {"profile_id": endpoint.profile_id, "instance_id": endpoint.instance_id, "purpose": "interactive",
              "scope": "host", "subject": subject}
    asked = json.dumps({"protocol": 1, "id": 1, "verb": "session-ticket", "params": params}).encode() + b"\n"
    reply = json.loads(private_control_query(control_home_for(home, endpoint), asked).split(b"\n", 1)[0])
    ticket = reply.get("result", reply).get("ticket") if isinstance(reply, dict) else None
    if not isinstance(ticket, str) or not ticket:
        raise ValueError("the owner minted no ticket")
    return ticket
