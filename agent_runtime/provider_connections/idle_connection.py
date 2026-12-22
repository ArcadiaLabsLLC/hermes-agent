"""Between turns, keep the next turn's provider connection open: one ``HEAD`` per keeper tick.

h-idle-turn (2026-10-07): once the keep-warm has stopped, the pool reaps the last connection 20 s
after a turn, and the first turn after a pause handshook (``conn=new``). Each actor's
:class:`~agent_runtime.provider_connections.connection_target.ConnectionTarget` is remembered here (the
pre-connect's, or resolved on the keeper's first tick: h-idle-socket, a chat never pre-connected
read ``socket=no_target`` on every tick), and the idle keeper (``agent_runtime.chat_turn.engine.idle_turn_keeper``)
sends ONE ``HEAD`` on the most recently active chat's connection (:func:`refresh_idle_connection`).
The table is keyed by the actor object itself and holds it weakly: an actor that is gone leaves
it, and a later actor never reads a dead one's record.

h-idle-cold (2026-10-16): a serve with resident chats off builds a fresh actor every turn and
drops it at turn end, so no actor is left to read; the keeper then sends its ``HEAD`` through a
client of its own on the process-shared pool the next turn's fresh client mounts
(:func:`remember_process_target`, :func:`refresh_process_connection`).
"""

from __future__ import annotations

import logging
import threading
import weakref
from typing import Any

from agent_runtime.vocabulary import register_process_state
from agent_runtime.provider_connections.connection_target import (
    STATUS_NO_CLIENT,
    STATUS_NO_TARGET,
    Address,
    ConnectionTarget,
    address_of,
    head_once,
    resolve,
)

__layer__ = "policy"

logger = logging.getLogger(__name__)

IDLE_KEEPWARM_RECEIPT = "persona_chat_idle_keepwarm host=%s status=%s kept=%d elapsed_ms=%d"

#: actor -> the connection its turns ride, held weakly by the actor.
_IDLE_TARGETS: weakref.WeakKeyDictionary[Any, ConnectionTarget] = weakref.WeakKeyDictionary()
_LOCK = threading.Lock()


def remember(agent: Any, target: ConnectionTarget) -> None:
    """Record ``target`` as the connection ``agent``'s turns ride (an actor that takes no weak ref is skipped)."""

    with _LOCK:
        try:
            _IDLE_TARGETS[agent] = target
        except TypeError:
            pass


def _idle_target(agent: Any) -> ConnectionTarget | str:
    with _LOCK:
        try:
            target = _IDLE_TARGETS.get(agent)
        except TypeError:
            target = None
    if target is not None and not target.closed:
        return target
    target = resolve(agent)
    if not isinstance(target, str):
        remember(agent, target)
    return target


def refresh_idle_connection(agent: Any) -> str:
    """ONE ``HEAD`` on the connection ``agent``'s turns ride, between turns. Returns a status.

    One connection: an after-idle turn has no title upgrade racing it.
    """

    target = _idle_target(agent)
    return target if isinstance(target, str) else head_once(target, IDLE_KEEPWARM_RECEIPT)


class _ProcessTarget:
    """The last chat's address, held past its actor, and the keeper's own client for it."""

    def __init__(self) -> None:
        self.address: Address | None = None
        self.http: Any = None


_PROCESS_TARGET = _ProcessTarget()


def remember_process_target(agent: Any) -> None:
    """Record ``agent``'s base URL and identity headers for the idle keeper. Never raises."""

    try:
        address = address_of(agent)
        if isinstance(address, str):
            return
        with _LOCK:
            if _PROCESS_TARGET.address != address:
                _PROCESS_TARGET.address, _PROCESS_TARGET.http = address, None
    except Exception:
        logger.debug("process idle target not recorded", exc_info=True)


def refresh_process_connection() -> str:
    """ONE ``HEAD`` on the process-shared pool the next turn's fresh client will mount. Returns a status.

    The client is ``agent.process_bootstrap.build_keepalive_http_client`` for the remembered URL:
    every client it builds for that URL mounts the same shared transport, so the connection this
    keeps is the one a new actor's first request checks out.
    """

    with _LOCK:
        address, http = _PROCESS_TARGET.address, _PROCESS_TARGET.http
    if address is None:
        return STATUS_NO_TARGET
    if http is None:
        from agent.process_bootstrap import build_keepalive_http_client

        from agent_runtime.provider_connections.pool_verify import turn_pool_verify

        # The turn's own verify, or this HEAD warms a pool the turn never checks out.
        http = build_keepalive_http_client(address.url, verify=turn_pool_verify(address.url))
        if http is None:
            return STATUS_NO_CLIENT
        with _LOCK:
            if _PROCESS_TARGET.address == address:
                _PROCESS_TARGET.http = http
    return head_once(ConnectionTarget(http, address.url, address.host, address.headers), IDLE_KEEPWARM_RECEIPT)


def reset_process_target_for_tests() -> None:
    with _LOCK:
        _PROCESS_TARGET.address, _PROCESS_TARGET.http = None, None
        _IDLE_TARGETS.clear()


register_process_state(__name__, reset_process_target_for_tests, holds=("_PROCESS_TARGET", "_IDLE_TARGETS"))


__all__ = [
    "IDLE_KEEPWARM_RECEIPT",
    "refresh_idle_connection",
    "refresh_process_connection",
    "remember",
    "remember_process_target",
    "reset_process_target_for_tests",
]
