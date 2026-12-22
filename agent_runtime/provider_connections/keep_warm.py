"""Keep a freshly pre-connected actor's connections warm until its first request.

h-turn1-conn (2026-10-06): turn 1 has TWO requesters on the pool at once (the model request and
the title upgrade on its thread, which mounts the same process-shared transport), so the
pre-connect opens two connections and this chain re-uses them every
:data:`KEEPWARM_INTERVAL_SECONDS` (under the transport's 20 s ``keepalive_expiry``) until the
actor's first request, at most :data:`KEEPWARM_MAX_REFRESHES` times -- an operator who reads
before typing still finds them warm.

h-prep-contention (2026-10-06): every chain also stops once ANY turn in the process has sent its
request (:func:`note_process_request_sent`). An open's prewarm pass warmed eight actors whose
chains fired 30 refreshes in the minute the operator chatted with one of them, three inside one
turn's anchor -> ``request_sent`` window; by then the first-in-process handshake is paid and the
operator's own turns keep the pool warm.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from agent_runtime.provider_connections.connection_target import (
    STATUS_FAILED, ConnectionTarget, open_connections,
)

__layer__ = "policy"

logger = logging.getLogger(__name__)

KEEPWARM_RECEIPT = "persona_chat_actor_prewarm_keepwarm host=%s refresh=%d status=%s kept=%d elapsed_ms=%d"

#: Under the shared transport's ``keepalive_expiry`` (20 s,
#: ``agent/process_bootstrap.py::build_keepalive_http_client``).
KEEPWARM_INTERVAL_SECONDS = 15.0

#: About two minutes of an opened chat waiting for its first message.
KEEPWARM_MAX_REFRESHES = 8

#: Set by the first ``request_sent`` in this process; every keep-warm chain stops on it.
_PROCESS_REQUEST_SENT = threading.Event()


def note_process_request_sent() -> None:
    """A turn's request left this process: no actor's keep-warm refreshes again."""

    _PROCESS_REQUEST_SENT.set()


def first_request_seen(agent: Any) -> tuple[int, int]:
    """The actor's request counters: they move when its first turn reaches the provider."""

    return (int(getattr(agent, "session_api_calls", 0) or 0), int(getattr(agent, "_api_call_count", 0) or 0))


def keep_warm(agent: Any, target: ConnectionTarget, connections: int, seen: tuple[int, int],
              refresh: int = 1) -> None:
    """Arm one refresh of ``connections`` connections; it re-arms itself until the first request or the cap."""

    def fire() -> None:
        if target.closed or first_request_seen(agent) != seen or _PROCESS_REQUEST_SENT.is_set():
            return
        started = time.perf_counter()
        try:
            status, kept = open_connections(target, connections)
        except Exception:
            logger.debug("prewarm keep-warm failed for %s", target.host, exc_info=True)
            status, kept = STATUS_FAILED, 0
        logger.info(KEEPWARM_RECEIPT, target.host, refresh, status, kept,
                    max(0, int((time.perf_counter() - started) * 1000)))
        if status != STATUS_FAILED and refresh < KEEPWARM_MAX_REFRESHES:
            keep_warm(agent, target, connections, seen, refresh + 1)

    timer = threading.Timer(KEEPWARM_INTERVAL_SECONDS, fire)
    timer.daemon = True
    timer.name = "persona-chat-preconnect-keepwarm"
    timer.start()


__all__ = [
    "KEEPWARM_INTERVAL_SECONDS",
    "KEEPWARM_MAX_REFRESHES",
    "KEEPWARM_RECEIPT",
    "first_request_seen",
    "keep_warm",
    "note_process_request_sent",
]
