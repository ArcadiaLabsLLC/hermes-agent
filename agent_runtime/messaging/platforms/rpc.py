"""``runtime.messaging.*`` — the messaging stores' verbs (p10-messaging §3 M1).

``status`` and its subscription are ``read``. A subscription takes the same baseline and adds
``subscribed: true``; later ``runtime.messaging.lane.changed`` notifications contain only the platform
and its ``lane`` state. ``status.unsubscribe`` releases the caller's own feed. ``refused.recent`` is
``console`` beside ``operator.list`` since both name platform users. Writes are ``console`` and
``credential.set|clear`` also require the local console. Credential and platform writes wake the
running serve's lane. The bridge calls the same store operations through :func:`execute`.

The token never leaves: ``credential.set`` answers ``{"credential": "present"}``, ``status`` the same
word, the receipts carry the platform alone, and a crash answers a fixed sentence, never ``str(exc)``.
Refusals: ``invalid_request`` / ``unknown_platform`` / ``token_invalid`` (-32602), ``unknown_instance``
(4001), anything else ``messaging_unavailable`` (-32000), each with ``data.reason``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.store import PLUGIN_ID, harness_setting
from agent_runtime.serve_rpc.protocol import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, RpcContext, err, ok
from agent_runtime.work import emit
from agent_runtime.messaging.platforms import credentials
from agent_runtime.messaging.platforms import serve_lane
from agent_runtime.messaging.platforms.bindings import Binding, BindingStore, chat_key, field_text
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason, platform_of
from agent_runtime.messaging.platforms.operators import Operator, OperatorStore
from agent_runtime.messaging.platforms.refused import RefusedSenders
from agent_runtime.messaging.platforms.status_feed import LaneMark

__layer__ = "lanes"
__all__ = ["METHOD_PREFIX", "OPS", "TIERS", "execute", "register", "status"]

METHOD_PREFIX = "runtime.messaging."

REFUSAL_CODES: dict[Reason, int] = {
    Reason.INVALID: ERR_INVALID_PARAMS,
    Reason.UNKNOWN_PLATFORM: ERR_INVALID_PARAMS,
    Reason.TOKEN_INVALID: ERR_INVALID_PARAMS,
    Reason.UNKNOWN_INSTANCE: ERR_NOT_FOUND,
}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _instance_known(instance_id: str) -> bool:
    try:
        from agent_runtime.agents import PersonaInstanceStore

        return PersonaInstanceStore().get(instance_id) is not None
    except Exception:
        return False


def _optional_platform(params: Mapping[str, Any]) -> Platform | None:
    return platform_of(params["platform"]) if params.get("platform") else None


def _status_settings() -> dict[str, Any]:
    bindings, operators = BindingStore().list(), OperatorStore().list()
    return {
        "enabled": harness_setting("messaging_enabled", False) is True,
        "default_persona": harness_setting("messaging_default_persona", None) or None,
        "platforms": {
            platform.value: {
                "credential": credentials.credential_state(platform),
                "bindings": sum(1 for b in bindings if b.platform is platform),
                "operators": sum(1 for o in operators if o.platform is platform),
            }
            for platform in Platform
        },
    }


def _add_lanes(result: dict[str, Any], marks: dict[Platform, LaneMark]) -> dict[str, Any]:
    for platform in Platform:
        result["platforms"][platform.value]["lane"] = serve_lane.lane_state(platform, marks)
    return result


def status(_params: Mapping[str, Any], _by: str) -> dict[str, Any]:
    return _add_lanes(_status_settings(), serve_lane.lane_snapshot())


def _subscribe_status(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    key = None if context is None else context.connection_key
    sink = None if context is None else context.emit
    if key is None or sink is None:
        return err(rid, ERR_HANDLER_FAILED, "This connection cannot receive updates. Read runtime.messaging.status.",
                   {"reason": "no_push_channel"})
    lane = serve_lane.current()
    if lane is None:
        return err(rid, ERR_HANDLER_FAILED, "The messaging lane is unavailable.", {"reason": Reason.UNAVAILABLE.value})
    baseline = _status_settings()
    marks = lane.status_feed.subscribe(key, sink)
    if marks is None:
        return err(rid, ERR_HANDLER_FAILED, "A previous messaging update is still being sent. Retry this read.",
                   {"reason": "subscription_busy"})
    return ok(rid, _add_lanes(baseline, marks) | {"subscribed": True})


def _unsubscribe_status(rid: Any, _params: dict, context: RpcContext | None = None) -> dict:
    lane = serve_lane.current()
    if lane is not None and context is not None and context.connection_key is not None:
        lane.status_feed.unsubscribe(context.connection_key)
    return ok(rid, {"subscribed": False})


def _write_enabled(enabled: bool) -> None:
    """``plugins.entries.eternia-harness.settings.messaging_enabled`` through hermes's own config writer."""
    from hermes_cli.config import load_config, save_config

    config = load_config()
    node: dict[str, Any] = config
    for segment in ("plugins", "entries", PLUGIN_ID, "settings"):
        child = node.get(segment)
        if not isinstance(child, dict):
            child = node[segment] = {}
        node = child
    node["messaging_enabled"] = enabled
    save_config(config)


def _platform_switch(enabled: bool) -> Callable[[Mapping[str, Any], str], dict[str, Any]]:
    def switch(params: Mapping[str, Any], by: str) -> dict[str, Any]:
        platform = platform_of(params.get("platform") or Platform.TELEGRAM.value)
        _write_enabled(enabled)
        serve_lane.poke()
        emit("messaging.platform.enabled" if enabled else "messaging.platform.disabled", platform=platform.value, by=by)
        return {"platform": platform.value, "enabled": enabled, "lane": serve_lane.lane_state(platform)}
    return switch


def _binding_set(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    chat_id, thread_id = chat_key(params.get("chat_id"), params.get("thread_id"))
    instance_id = field_text(params.get("persona_instance_id"), "persona_instance_id")
    if not _instance_known(instance_id):
        raise MessagingRefused(Reason.UNKNOWN_INSTANCE, "persona_instance_id")
    binding = BindingStore().set(Binding(platform, chat_id, thread_id, instance_id, by, _now()))
    emit("messaging.binding.set", platform=platform.value, chat_id=chat_id, thread_id=thread_id,
         persona_instance_id=instance_id, by=by)
    return {"binding": binding.wire()}


def _binding_clear(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    chat_id, thread_id = chat_key(params.get("chat_id"), params.get("thread_id"))
    cleared = BindingStore().clear(platform, chat_id, thread_id)
    emit("messaging.binding.cleared", platform=platform.value, chat_id=chat_id, thread_id=thread_id,
         cleared=cleared, by=by)
    return {"cleared": cleared}


def _binding_list(params: Mapping[str, Any], _by: str) -> dict[str, Any]:
    return {"bindings": [b.wire() for b in BindingStore().list(_optional_platform(params))]}


def _operator_allow(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    user_id = field_text(params.get("user_id"), "user_id")
    display = field_text(params.get("display"), "display", required=False) or ""
    operator = OperatorStore().allow(Operator(platform, user_id, display, by, _now()))
    emit("messaging.operator.allowed", platform=platform.value, user_id=user_id, by=by)
    return {"operator": operator.wire()}


def _operator_revoke(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    user_id = field_text(params.get("user_id"), "user_id")
    revoked = OperatorStore().revoke(platform, user_id)
    emit("messaging.operator.revoked", platform=platform.value, user_id=user_id, revoked=revoked, by=by)
    return {"revoked": revoked}


def _operator_list(params: Mapping[str, Any], _by: str) -> dict[str, Any]:
    return {"operators": [o.wire() for o in OperatorStore().list(_optional_platform(params))]}


def _refused_recent(params: Mapping[str, Any], _by: str) -> dict[str, Any]:
    """The last refused strangers per platform, a user allowed since left out — the console's Allow list."""
    named = _optional_platform(params)
    platforms = [named] if named is not None else list(Platform)
    store, operators = RefusedSenders(), OperatorStore()
    return {"refused": {platform.value: [row for row in store.recent(platform)
                                         if not operators.is_allowed(platform, row["user_id"])]
                        for platform in platforms}}


def _credential_set(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    credentials.set_token(platform, params.get("token"))
    serve_lane.poke()
    emit("messaging.credential.set", platform=platform.value, by=by)
    return {"platform": platform.value, "credential": credentials.credential_state(platform)}


def _credential_clear(params: Mapping[str, Any], by: str) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    cleared = credentials.clear_token(platform)
    serve_lane.poke()
    emit("messaging.credential.cleared", platform=platform.value, cleared=cleared, by=by)
    return {"platform": platform.value, "cleared": cleared, "credential": credentials.credential_state(platform)}


#: op -> (tier, service function). The one routing table: the registration, the tiers and the bridge read it.
OPS: dict[str, tuple[str, Callable[[Mapping[str, Any], str], dict[str, Any]]]] = {
    "status": (TIER_READ, status),
    "binding.set": (TIER_CONSOLE, _binding_set),
    "binding.clear": (TIER_CONSOLE, _binding_clear),
    "binding.list": (TIER_CONSOLE, _binding_list),
    "operator.allow": (TIER_CONSOLE, _operator_allow),
    "operator.revoke": (TIER_CONSOLE, _operator_revoke),
    "operator.list": (TIER_CONSOLE, _operator_list),
    "refused.recent": (TIER_CONSOLE, _refused_recent),
    "credential.set": (TIER_CONSOLE, _credential_set),
    "credential.clear": (TIER_CONSOLE, _credential_clear),
    "platform.enable": (TIER_CONSOLE, _platform_switch(True)),
    "platform.disable": (TIER_CONSOLE, _platform_switch(False)),
}

# These two connection operations are RPC-only; the bridge has no push channel.
_SUBSCRIPTION_OPS = {"status.subscribe": _subscribe_status, "status.unsubscribe": _unsubscribe_status}
TIERS: dict[str, str] = (
    {METHOD_PREFIX + op: tier for op, (tier, _fn) in OPS.items()}
    | {METHOD_PREFIX + op: TIER_READ for op in _SUBSCRIPTION_OPS}
)


def execute(op: str, params: Mapping[str, Any] | None, *, by: str) -> dict[str, Any]:
    """Run one op. Raises :class:`MessagingRefused`; the RPC handler and the bridge both call this."""
    row = OPS.get(op)
    if row is None:
        raise MessagingRefused(Reason.INVALID, "op")
    return row[1](dict(params or {}), by)


def _rpc_reply(rid: Any, op: str, params: Any, by: str) -> dict:
    try:
        return ok(rid, execute(op, params if isinstance(params, Mapping) else {}, by=by))
    except MessagingRefused as refusal:
        return err(rid, REFUSAL_CODES.get(refusal.reason, ERR_HANDLER_FAILED), "This messaging request could not be accepted.",
                   {"reason": refusal.reason.value, "detail": refusal.detail})
    except Exception:
        return err(rid, ERR_HANDLER_FAILED, "The messaging settings could not be read or written.",
                   {"reason": Reason.UNAVAILABLE.value})


def _handler(op: str):
    def handle(rid, params, context=None):
        caller = getattr(context, "caller", None)
        return _rpc_reply(rid, op, params, f"rpc:{getattr(caller, 'kind', 'unknown')}")
    return handle


def register(method) -> None:
    for op, (tier, _fn) in OPS.items():
        method(METHOD_PREFIX + op, tier=tier)(_handler(op))
    for op, handle in _SUBSCRIPTION_OPS.items():
        method(METHOD_PREFIX + op, tier=TIER_READ)(handle)
