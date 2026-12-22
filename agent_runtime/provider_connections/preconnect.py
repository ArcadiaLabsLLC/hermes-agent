"""Open the provider connection on the prewarm thread, not on the first turn.

h-turn1 A4 (``docs/agent-runtime-harness/archive/turn-latency-h-turn1-2026-10-05.md``).
A resident actor's OpenAI client rides upstream's process-shared keepalive
transport (``agent/process_bootstrap.py::build_keepalive_http_client``), so a
chat's first turn opens a connection. The FIRST one in the process pays the
resolver, the first full TLS handshake and the certificate chain (262-1,454 ms
on record, every later one 21-56 ms). One ``HEAD`` to the provider's base URL
through the actor's OWN transport, right after the prewarm built it, moves that
first-in-process cost here.

The connection is resolved once (``connection_target``: the client the turn checks out, its
URL, its identity headers); the keep-warm chain until the first request is ``keep_warm`` and the
between-turns keeper is ``idle_connection``.

What it does not do: send a body, call a model, or carry a credential (the SDK
and the SDK-free client both add auth per request, never on the ``httpx.Client``,
and ``connection_target.IDENTITY_HEADERS`` admits no other header);
change the transport's own ``keepalive_expiry`` (upstream's value, unchanged by
ruling A4-r1 -- the keep-warm re-uses the connections inside it, and stops at
the actor's first request); touch a loopback provider (a local router has
no handshake worth moving). Fail-open: a refusal or a timeout is a receipt, never
an error, and the turn opens its own connection exactly as before.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from agent_runtime.provider_connections.connection_target import STATUS_FAILED, open_connections, resolve
from agent_runtime.provider_connections.idle_connection import remember
from agent_runtime.provider_connections.keep_warm import first_request_seen, keep_warm

__layer__ = "policy"

logger = logging.getLogger(__name__)

PRECONNECT_RECEIPT = "persona_chat_actor_prewarm_connect host=%s status=%s kept=%d elapsed_ms=%d"

#: Connections turn 1 needs at once: its model request and its title upgrade.
PRECONNECT_CONNECTIONS = 2

#: ``profile_timing`` key the prewarm writes when it opened a connection.
PREWARM_CONNECT_MS = "prewarm_connect_ms"


def preopen_provider_connection(agent: Any, timing: dict[str, Any]) -> str:
    """Credential-free ``HEAD`` requests to ``agent``'s base URL, under the actor's identity. Returns a status.

    The status is the first response code as a string, or one of the ``STATUS_*`` tokens of
    ``connection_target``. Writes :data:`PREWARM_CONNECT_MS` only when a request was sent; arms
    the keep-warm chain when the server kept a connection.
    """

    target = resolve(agent)
    if isinstance(target, str):
        return target
    remember(agent, target)
    started = time.perf_counter()
    kept = 0
    try:
        status, kept = open_connections(target, PRECONNECT_CONNECTIONS)
    except Exception:
        logger.debug("prewarm provider pre-connect failed for %s", target.host, exc_info=True)
        status = STATUS_FAILED
    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    timing[PREWARM_CONNECT_MS] = elapsed_ms
    logger.info(PRECONNECT_RECEIPT, target.host, status, kept, elapsed_ms)
    if kept:
        keep_warm(agent, target, PRECONNECT_CONNECTIONS, first_request_seen(agent))
    return status


__all__ = [
    "PRECONNECT_CONNECTIONS",
    "PRECONNECT_RECEIPT",
    "PREWARM_CONNECT_MS",
    "preopen_provider_connection",
]
