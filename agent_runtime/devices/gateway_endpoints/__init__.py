"""Where the other install should dial this one — the address & dial POLICY.

Moved DOWN out of ``hermes_cli.harness_parts.gateway_commands`` (layout sheet
``gateway_commands.md`` §1) so the runtime's own dial (``gateway_peers.dial``)
and the serve boot's announce stop importing the CLI. Nothing in this package
imports ``hermes_cli`` except the one public upstream read inside
``gateway_listen_config`` (``hermes_cli.config.load_config_readonly``, lazy).

The package map (program rule 16), lowest layer first — no module imports one
above it (W0-G6):

Policy:

- ``addresses``: Address arithmetic with no I/O: filters offered addresses, tests private and same-subnet ranges,
  ranks dial order and names a failed dial's cause.

Stores:

- ``routes``: Finds the address that owns the default route on Windows, macOS or Linux, by parsing one bounded
  routing-table command.
- ``route_command``: Runs the routing-table command for ``routes``, kept separate so a profile such as the phone can
  leave the spawn out.
- ``candidates``: Answers where another install should dial this one: the listener endpoint, this machine's
  addresses in dial order, the candidate list and the dial host, and whether a failed dial was local.

Entry points and the modules an agent opens: ``candidate_endpoints`` /
``dial_host`` / ``listener_endpoint`` (callers: ``gateway_peers.dial``,
``serve/boot_sockets``, ``gateway id``, the payload writers) — candidates,
routes, addresses; ``classify_dial_error`` (caller: ``gateway_peers.dial``,
``peers join``) — candidates, addresses.

Stores written: none. ``routes`` spawns ``route`` / ``ip`` / ``ifconfig`` and
``candidates`` opens a datagram socket that sends nothing; both read only.
"""

from __future__ import annotations

from .addresses import (
    DIAL_LOCAL_POLICY,
    DIAL_UNREACHABLE,
    LOCAL_POLICY_SENTENCE,
    MAX_CANDIDATE_ENDPOINTS,
)
from .candidates import (
    SOURCE_CONFIG,
    SOURCE_LIVE,
    SOURCE_NOT_LISTENING,
    SOURCE_UNKNOWN,
    candidate_endpoints,
    endpoints_for_listener,
    published_endpoint,
    classify_dial_error,
    dial_host,
    gateway_listen_config,
    listener_endpoint,
    machine_addresses,
)
from .routes import (
    ROUTE_PROBES,
    default_route_address,
    first_inet_address,
    linux_default_route,
    macos_default_route_interface,
    run_route_command,
    windows_default_route_address,
)

__layer__ = "stores"

__all__ = [
    "DIAL_LOCAL_POLICY",
    "DIAL_UNREACHABLE",
    "LOCAL_POLICY_SENTENCE",
    "MAX_CANDIDATE_ENDPOINTS",
    "ROUTE_PROBES",
    "SOURCE_CONFIG",
    "SOURCE_LIVE",
    "SOURCE_NOT_LISTENING",
    "SOURCE_UNKNOWN",
    "candidate_endpoints",
    "endpoints_for_listener",
    "published_endpoint",
    "classify_dial_error",
    "default_route_address",
    "dial_host",
    "first_inet_address",
    "gateway_listen_config",
    "linux_default_route",
    "listener_endpoint",
    "machine_addresses",
    "macos_default_route_interface",
    "run_route_command",
    "windows_default_route_address",
]
