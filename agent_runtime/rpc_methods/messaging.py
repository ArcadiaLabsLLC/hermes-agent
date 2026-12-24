"""``runtime.messaging.*`` — the messaging verbs as named calls.

Wiring over the ``messaging`` door (:mod:`agent_runtime.messaging`): each method checks its params are a
mapping, calls one door function and shapes the answer. ``status`` and its subscription are ``read``; a
subscription takes the same baseline and adds ``subscribed: true``; later ``runtime.messaging.lane.changed``
notifications carry only the platform and its ``lane`` state. ``status.unsubscribe`` releases the caller's
own feed. Every other tier is the door's verb table. The ``binding`` verbs ask a paired account about the agent a
chat is bound to (``account_fence``): one it may not see is answered as one that is not there. The people and the
platform switch answer this computer and its own account's devices (:data:`_ACCOUNTS_OWN`).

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
from agent_runtime.messaging import BindingStore, MessagingRefused, Platform, Reason
from agent_runtime.rpc_methods.account_fence import changes, on_this_account, readable_agent_rows
from agent_runtime.serve_methods import ERR_NOT_FOUND, RpcContext, defer_read, err, ok, refused_frame
from agent_runtime.vocabulary import TIER_READ

__layer__ = "lanes"
__all__ = ["METHOD_PREFIX", "TIERS", "register"]

METHOD_PREFIX = "runtime.messaging."

_SUBSCRIPTION_OPS = ("status.subscribe", "status.unsubscribe")
TIERS: dict[str, str] = (
    {METHOD_PREFIX + op: tier for op, (tier, _fn) in MESSAGING_VERBS.items()}
    | {METHOD_PREFIX + op: TIER_READ for op in _SUBSCRIPTION_OPS}
)


#: Who may write to this computer's agents from a platform, and whether they may: this computer's account's own, as its
#: schedules are, for an allowed person reaches every bound chat.
_ACCOUNTS_OWN = frozenset({"operator.allow", "operator.revoke", "operator.list", "refused.recent",
                           "platform.enable", "platform.disable"})


def _verb(op: str):
    def handle(rid: Any, params: Any, context: RpcContext | None = None) -> dict:
        # MUTATION: skip this and test_what_is_the_accounts_own's other account lets a person in.
        if op in _ACCOUNTS_OWN and not on_this_account(context):
            from agent_runtime.work import accounts_own_refusal

            raise accounts_own_refusal()
        caller = getattr(context, "caller", None)
        return ok(rid, run_messaging_verb(op, params if isinstance(params, Mapping) else {},
                                          by=f"rpc:{getattr(caller, 'kind', 'unknown')}"))
    return handle


def _holder(params: dict) -> dict[str, str]:
    """The agent the named chat is bound to now, by the param that names the chat."""
    try:
        bound = BindingStore().get(Platform(str(params.get("platform") or "").strip().lower()),
                                   params.get("chat_id"), params.get("thread_id"))
    except (ValueError, MessagingRefused):  # no such platform or chat: the verb's own to refuse
        return {}
    return {} if bound is None else {"chat_id": bound.persona_instance_id}


def _not_bound(rid: Any, key: str, value: Any) -> dict:
    """``binding.set``'s answer about an agent it may not name, as for one there is not; and about a chat whose agent
    it may not change."""
    if key == "persona_instance_id":
        return refused_frame(rid, METHOD_PREFIX + "binding.set", MessagingRefused(Reason.UNKNOWN_INSTANCE, key))
    return err(rid, ERR_NOT_FOUND, "No such chat.", {"reason": "not_found", key: value})


def _binding_list(rid: Any, params: Any, context: RpcContext | None = None) -> dict:
    def answer() -> dict:
        frame = _verb("binding.list")(rid, params, context)
        rows, checked = readable_agent_rows(frame["result"]["bindings"], context)
        return ok(rid, {"bindings": rows, **({} if checked else {"complete": False})})

    return defer_read(rid, METHOD_PREFIX + "binding.list", context, answer)


#: The verbs that name an agent, or a chat bound to one: a paired account's are asked about that agent.
_OF_AN_AGENT = {
    "binding.set": changes("persona_instance_id", holds=_holder, missing=_not_bound)(_verb("binding.set")),
    "binding.clear": changes(holds=_holder, missing=lambda rid, key, value: ok(rid, {"cleared": False}))(
        _verb("binding.clear")),
    "binding.list": _binding_list,
}


def _subscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    return ok(rid, subscribe_messaging_status(None if context is None else context.connection_key,
                                              None if context is None else context.emit))


def _unsubscribe(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    return ok(rid, unsubscribe_messaging_status(None if context is None else context.connection_key))


def register(method) -> None:
    for op, (tier, _fn) in MESSAGING_VERBS.items():
        method(METHOD_PREFIX + op, tier=tier)(_OF_AN_AGENT.get(op) or _verb(op))
    method(METHOD_PREFIX + "status.subscribe", tier=TIER_READ)(_subscribe)
    method(METHOD_PREFIX + "status.unsubscribe", tier=TIER_READ)(_unsubscribe)
