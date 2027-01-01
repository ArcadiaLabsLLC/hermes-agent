"""``runtime.gateway.attach``: the sessions-only session owner of this runtime root, and one host ticket to dial it.

Chats run on upstream's session authority (``/api/ws``, ``hermes-gateway-v1``). One owner serves a runtime root
and every persona in it. This starts it through upstream's own ensure (idle exit, no messaging platform, no cron
ticker; the owner ends itself once no client, ticket or work is left), then mints a host-scoped ticket from its
control socket: one socket may run every persona of the root, and the other root's url refuses the ticket.
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from agent_runtime.serve.lifecycle.loaded_report import join_the_recording
from agent_runtime.serve.lifecycle.owner_change import OwnerRefused, answering_owner, current_owner
from agent_runtime.vocabulary import register_process_state, start_serve_thread
from hermes_constants import get_default_hermes_root

__layer__ = "lanes"
__all__ = ["SessionOwnerUnavailable", "attach_session_owner", "renew_session_owner_soon", "start_session_owner"]

logger = logging.getLogger(__name__)

#: Upstream's single-use ticket lives 30 s (``gateway.control_socket``); the mint answers the token alone.
TICKET_EXPIRES_IN_SECONDS = 30


class SessionOwnerUnavailable(RuntimeError):
    """No owner to dial: ``state`` and ``reason`` are upstream's bounded verdict words, ``detail`` its repair hint."""

    def __init__(self, state: str, reason: str, detail: str | None = None):
        super().__init__(f"gateway {state}: {reason}")
        self.state, self.reason, self.detail = state, reason, detail


#: The start a serve has under way for a home: an attach joins it and says what it says.
_starting: dict[Path, Future[tuple[Path | None, Any]]] = {}


def start_session_owner(home: Path) -> None:
    """Have the owner of ``home`` up by the time it is asked for, beside the serve's own start. The same start as an
    attach's, so one owner at most and none during an update; what goes wrong is the next attach's to say."""
    mine = _starting[home] = Future()
    try:
        mine.set_result(_owner_for(home))
    except Exception as exc:
        logger.info("the session owner did not start beside the serve: %s", exc)
        mine.set_exception(exc)
    finally:
        _starting.pop(home, None)


#: How long a changed engine waits for another change, so that several at once are one look at the owner.
RENEW_AFTER_SECONDS = 1.0
_renewing: set[Path] = set()
register_process_state(__name__, _renewing.clear, holds=("_renewing",))


def renew_session_owner_soon(home: Path) -> None:
    """What this serve runs on changed while it was up (an engine turned on): look at the owner again as at the
    serve's own start, beside the call that changed it. An owner that is not there stays so; an idle one leaves for a
    new one now, a busy one after its work."""

    # MUTATION: start one for each and test_two_engines_turned_on_at_once_are_one_look counts two.
    if home not in _renewing:
        _renewing.add(home)
        start_serve_thread(_renew_session_owner, args=(home,), name="harness-serve-session-owner-renewal")


def _renew_session_owner(home: Path) -> None:
    time.sleep(RENEW_AFTER_SECONDS)
    _renewing.discard(home)
    try:
        if answering_owner(get_default_hermes_root(home=home)) is not None:
            start_session_owner(home)
    except Exception:
        logger.warning("the session owner was not looked at again after a change of engines", exc_info=True)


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
    from hermes_cli.gateway_runtime import attachable
    from hermes_cli.gateway_runtime_attach import TicketUnavailable, mint_ticket
    from hermes_cli.gateway_runtime_discovery import DiscoveryError

    # MUTATION: never join it and test_an_attach_says_what_the_start_under_way_says asks for a second start.
    owner_home, found = under_way.result() if (under_way := _starting.get(home)) else _owner_for(home)
    if not attachable(found):
        raise SessionOwnerUnavailable(found.state, found.reason_code or "not_ready", found.detail)
    if found.state == "ready":
        _serve_every_profile(home)
    try:
        if subject is None:
            return found.endpoint, mint_ticket(owner_home, found.endpoint, scope="host")
        return found.endpoint, _ticket_for(owner_home, found.endpoint, subject)
    except TicketUnavailable as exc:
        raise SessionOwnerUnavailable("inaccessible", "ticket_unavailable", exc.detail or exc.reason) from exc
    except (DiscoveryError, OSError, ValueError) as exc:
        raise SessionOwnerUnavailable("inaccessible", "ticket_unavailable", type(exc).__name__) from exc


def _owner_for(home: Path) -> tuple[Path | None, Any]:
    """The home whose control socket answers for ``home``, and upstream's verdict on its owner, started if absent."""
    from hermes_cli.gateway_lock_repair import lock_decision
    from hermes_cli.gateway_runtime import gateway_profile_home, run_elsewhere_verdict

    if (found := run_elsewhere_verdict(home)) is not None:  # as given: resolving may lead out of the root
        return None, found
    with lock_decision(home):
        owner_home = gateway_profile_home(home)
        try:
            found = current_owner(owner_home)
            join_the_recording(home)
            return owner_home, found
        except OwnerRefused as exc:
            raise SessionOwnerUnavailable("draining", exc.reason, str(exc)) from exc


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
