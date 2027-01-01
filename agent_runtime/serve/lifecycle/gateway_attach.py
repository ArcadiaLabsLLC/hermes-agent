"""``runtime.gateway.attach``: where Eternia dials the chats of this runtime root, and one host ticket to do it.

Chats run on upstream's session authority (``/api/ws``, ``hermes-gateway-v1``) in this very program
(``serve_process.embedded_authority``), which serves the root and every persona in it. An attach waits until it takes
chats, then mints a host-scoped ticket from its control socket: one socket may run every persona of the root, and another
root's url refuses the ticket.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from agent_runtime.serve.lifecycle.files_replaced import an_update_is_at_work, files_were_replaced
from agent_runtime.serve.lifecycle.owner_change import OtherHermes, OwnerRefused, other_hermes, stop_session_owner

__layer__ = "lanes"
__all__ = ["SessionOwnerUnavailable", "attach_session_owner", "make_room_for_the_owner"]

logger = logging.getLogger(__name__)

#: Upstream's single-use ticket lives 30 s (``gateway.control_socket``); the mint answers the token alone.
TICKET_EXPIRES_IN_SECONDS = 30


class SessionOwnerUnavailable(RuntimeError):
    """No owner to dial: ``state`` and ``reason`` are upstream's bounded verdict words, ``detail`` its repair hint.
    ``other``: who else runs these chats."""

    def __init__(self, state: str, reason: str, detail: str | None = None, other: OtherHermes | None = None):
        super().__init__(f"gateway {state}: {reason}")
        self.state, self.reason, self.detail, self.other = state, reason, detail, other


def make_room_for_the_owner(root: Path) -> None:
    """Before this program takes the chats of ``root``: the chats' own process of an older Eternia leaves once idle. Any
    other Hermes keeps them until the person says otherwise (``stop_other_hermes``), and while an update holds the install
    nobody takes them, nor does a program whose own files it replaced: :class:`OwnerRefused`."""
    if an_update_is_at_work(root):
        raise OwnerRefused("update_paused", "the agents are being updated")
    # MUTATION: start all the same and a chat made after an update that ran during this start is an error.
    if files_were_replaced():
        raise OwnerRefused("owner_changing", "Hermes was updated while it started; Eternia starts it again")
    # MUTATION: start all the same and test_an_attach_says_why_this_serve_has_no_chats takes the chats.
    if (other := other_hermes(root)) is not None:
        raise OwnerRefused("owner_not_ours", "another Hermes on this computer runs these chats", other)
    if stop_session_owner(root).state != "gone":
        raise OwnerRefused("owner_finishing", "an older Eternia's chats are still at work")


def attach_session_owner(home: Path) -> dict[str, Any]:
    """The url, protocol, a fresh host ticket and the endpoint of the gateway serving ``home``, once it takes chats.
    Raises :class:`SessionOwnerUnavailable` when it did not start or its ticket cannot be minted."""
    from agent_runtime.store import owner_in_this_process
    from hermes_cli.gateway_client import GATEWAY_WS_PROTOCOL, GatewayUnavailableError, gateway_ws_target
    from hermes_cli.gateway_runtime import attachable, control_home_for, discover_gateway_endpoint, run_elsewhere_verdict
    from hermes_cli.gateway_runtime_attach import TicketUnavailable, mint_ticket

    if (elsewhere := run_elsewhere_verdict(home)) is not None:
        raise SessionOwnerUnavailable(elsewhere.state, elsewhere.reason_code or "not_ready", elsewhere.detail)
    if (here := owner_in_this_process()) is None:  # another serve of this root runs them, or this one ends
        raise SessionOwnerUnavailable("absent", "not_ready")
    try:
        here.start()
    except GatewayUnavailableError as exc:
        raise SessionOwnerUnavailable(exc.state, exc.reason_code or "not_ready", str(exc),
                                      getattr(exc.__cause__, "other", None)) from exc
    _serve_every_profile(home)
    found = discover_gateway_endpoint(home)
    if not attachable(found):
        raise SessionOwnerUnavailable(found.state, found.reason_code or "not_ready", found.detail)
    endpoint = found.endpoint
    try:
        ticket = mint_ticket(control_home_for(home, endpoint), endpoint, scope="host")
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


def _serve_every_profile(home: Path) -> None:
    """Have the owner of ``home``'s root serve each profile it does not know yet. It lists ``profiles/`` as it starts:
    the note of one made before it could answer is lost, and its own next look is half a minute away."""
    from gateway.control_socket import identify_gateway, rescan_gateway_profiles
    from hermes_cli.profiles import profiles_to_serve
    from hermes_constants import get_default_hermes_root

    root = get_default_hermes_root(home=home)
    said = identify_gateway(root)
    if said is None:
        return
    served, parked = {each["home"] for each in said.get("served_profiles") or ()}, said.get("parked_profiles") or {}
    # MUTATION: leave this out and test_a_new_agent_answers_its_first_message is refused as profile_mismatch.
    try:
        missing = [name for name, its in profiles_to_serve(multiplex=True)
                   if str(its.resolve()) not in served and name not in parked]
    except OSError:
        return logger.warning("which profiles the session owner lacks could not be read", exc_info=True)
    if missing:
        answer = rescan_gateway_profiles(root) or {}
        logger.info("the session owner did not know %s yet: now serving %s", missing, answer.get("added"))
