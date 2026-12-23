"""``runtime.messaging.*`` — the messaging verbs as named calls (p10-messaging §3 M1).

Wiring over the ``messaging`` door (:mod:`agent_runtime.messaging`): each method checks its params are a
mapping, calls one door function and shapes the answer. ``status`` and its subscription are ``read``; a
subscription takes the same baseline and adds ``subscribed: true``; later ``runtime.messaging.lane.changed``
notifications carry only the platform and its ``lane`` state. ``status.unsubscribe`` releases the caller's
own feed. Every other tier is the door's verb table.

Refusals: ``invalid_request`` / ``unknown_platform`` / ``token_invalid`` (-32602), ``unknown_instance``
(4001), ``messaging_unavailable`` (-32000), each with ``data.reason`` (see ``MessagingRefused``). Registered only where the bridge part runs (both bundles switch it off).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.messaging import (
    MESSAGING_VERBS,
    run_messaging_verb,
    subscribe_messaging_status,
    unsubscribe_messaging_status,
)
from agent_runtime.serve_methods import RpcContext, ok
from agent_runtime.vocabulary import TIER_READ

__layer__ = "lanes"
__all__ = ["METHOD_PREFIX", "TIERS", "register"]

METHOD_PREFIX = "runtime.messaging."

_SUBSCRIPTION_OPS = ("status.subscribe", "status.unsubscribe")
TIERS: dict[str, str] = (
    {METHOD_PREFIX + op: tier for op, (tier, _fn) in MESSAGING_VERBS.items()}
    | {METHOD_PREFIX + op: TIER_READ for op in _SUBSCRIPTION_OPS}
)


def _verb(op: str):
    def handle(rid: Any, params: Any, context: RpcContext | None = None) -> dict:
        caller = getattr(context, "caller", None)
        return ok(rid, run_messaging_verb(op, params if isinstance(params, Mapping) else {},
                                          by=f"rpc:{getattr(caller, 'kind', 'unknown')}"))
    return handle


def _subscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    return ok(rid, subscribe_messaging_status(None if context is None else context.connection_key,
                                              None if context is None else context.emit))


def _unsubscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    return ok(rid, unsubscribe_messaging_status(None if context is None else context.connection_key))


def register(method) -> None:
    for op, (tier, _fn) in MESSAGING_VERBS.items():
        method(METHOD_PREFIX + op, tier=tier)(_verb(op))
    method(METHOD_PREFIX + "status.subscribe", tier=TIER_READ)(_subscribe)
    method(METHOD_PREFIX + "status.unsubscribe", tier=TIER_READ)(_unsubscribe)
