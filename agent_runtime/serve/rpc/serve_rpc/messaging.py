"""``runtime.messaging.*`` — the messaging verbs as named calls (p10-messaging §3 M1).

Wiring over the ``messaging`` door (:mod:`agent_runtime.messaging`): each method checks its params are a
mapping, calls one door function and shapes the answer. ``status`` and its subscription are ``read``; a
subscription takes the same baseline and adds ``subscribed: true``; later ``runtime.messaging.lane.changed``
notifications carry only the platform and its ``lane`` state. ``status.unsubscribe`` releases the caller's
own feed. Every other tier is the door's verb table.

Refusals: ``invalid_request`` / ``unknown_platform`` / ``token_invalid`` (-32602), ``unknown_instance``
(4001), anything else ``messaging_unavailable`` (-32000), each with ``data.reason``; a crash answers a fixed
sentence, never ``str(exc)``. Registered only where the bridge part runs (both bundles switch it off).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.messaging import (
    MESSAGING_VERBS,
    MessagingRefused,
    Reason,
    run_messaging_verb,
    subscribe_messaging_status,
    unsubscribe_messaging_status,
)
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, RpcContext, err, ok
from agent_runtime.vocabulary import TIER_READ

__layer__ = "lanes"
__all__ = ["METHOD_PREFIX", "TIERS", "register"]

METHOD_PREFIX = "runtime.messaging."

REFUSAL_CODES: dict[Reason, int] = {
    Reason.INVALID: ERR_INVALID_PARAMS,
    Reason.UNKNOWN_PLATFORM: ERR_INVALID_PARAMS,
    Reason.TOKEN_INVALID: ERR_INVALID_PARAMS,
    Reason.UNKNOWN_INSTANCE: ERR_NOT_FOUND,
}

#: The subscription's refusals, worded for the caller.
_SUBSCRIPTION_WORDS: dict[Reason, str] = {
    Reason.NO_PUSH_CHANNEL: "This connection cannot receive updates. Read runtime.messaging.status.",
    Reason.UNAVAILABLE: "The messaging lane is unavailable.",
    Reason.SUBSCRIPTION_BUSY: "A previous messaging update is still being sent. Retry this read.",
}

_SUBSCRIPTION_OPS = ("status.subscribe", "status.unsubscribe")
TIERS: dict[str, str] = (
    {METHOD_PREFIX + op: tier for op, (tier, _fn) in MESSAGING_VERBS.items()}
    | {METHOD_PREFIX + op: TIER_READ for op in _SUBSCRIPTION_OPS}
)


def _verb(op: str):
    def handle(rid: Any, params: Any, context: RpcContext | None = None) -> dict:
        caller = getattr(context, "caller", None)
        try:
            return ok(rid, run_messaging_verb(op, params if isinstance(params, Mapping) else {},
                                              by=f"rpc:{getattr(caller, 'kind', 'unknown')}"))
        except MessagingRefused as refusal:
            return err(rid, REFUSAL_CODES.get(refusal.reason, ERR_HANDLER_FAILED),
                       "This messaging request could not be accepted.",
                       {"reason": refusal.reason.value, "detail": refusal.detail})
        except Exception:
            return err(rid, ERR_HANDLER_FAILED, "The messaging settings could not be read or written.",
                       {"reason": Reason.UNAVAILABLE.value})
    return handle


def _subscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    try:
        return ok(rid, subscribe_messaging_status(None if context is None else context.connection_key,
                                                  None if context is None else context.emit))
    except MessagingRefused as refusal:
        return err(rid, ERR_HANDLER_FAILED, _SUBSCRIPTION_WORDS[refusal.reason], {"reason": refusal.reason.value})


def _unsubscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    return ok(rid, unsubscribe_messaging_status(None if context is None else context.connection_key))


def register(method) -> None:
    for op, (tier, _fn) in MESSAGING_VERBS.items():
        method(METHOD_PREFIX + op, tier=tier)(_verb(op))
    method(METHOD_PREFIX + "status.subscribe", tier=TIER_READ)(_subscribe)
    method(METHOD_PREFIX + "status.unsubscribe", tier=TIER_READ)(_unsubscribe)
