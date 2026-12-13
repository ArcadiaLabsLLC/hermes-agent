"""The messaging stores' verbs (p10-messaging §3 M1): one table, read by the serve's ``runtime.messaging.*``
methods and by the bridge.

:data:`MESSAGING_VERBS` maps each verb to its tier and service function; :func:`run_messaging_verb` runs one
and raises :class:`MessagingRefused`. ``status`` is ``read``; ``refused.recent`` is ``console`` beside
``operator.list`` since both name platform users; writes are ``console``. Credential and platform writes wake
the running serve's lane. The status feed's subscription is a connection operation, so it is two functions
(:func:`subscribe_messaging_status`, :func:`unsubscribe_messaging_status`) that refuse with a typed reason;
the serve maps every reason to its code and words (``agent_runtime/serve/rpc/serve_rpc/messaging.py``).

The token never leaves: ``credential.set`` answers ``{"credential": "present"}``, ``status`` the same word,
the receipts carry the platform alone.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping
from datetime import UTC, datetime
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.store import PLUGIN_ID, harness_setting
from agent_runtime.work import emit
from agent_runtime.messaging.platforms import credentials, serve_lane
from agent_runtime.messaging.platforms.bindings import Binding, BindingStore, chat_key, field_text
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason, platform_of
from agent_runtime.messaging.platforms.operators import Operator, OperatorStore
from agent_runtime.messaging.platforms.refused import RefusedSenders
from agent_runtime.messaging.platforms.status_feed import LaneMark

__layer__ = "lanes"
__all__ = [
    "MESSAGING_VERBS",
    "messaging_status",
    "run_messaging_verb",
    "subscribe_messaging_status",
    "unsubscribe_messaging_status",
]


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


def messaging_status(_params: Mapping[str, Any], _by: str) -> dict[str, Any]:
    return _add_lanes(_status_settings(), serve_lane.lane_snapshot())


def subscribe_messaging_status(connection_key: Hashable | None, sink: Callable | None) -> dict[str, Any]:
    """The status baseline plus ``subscribed: true``; later lane changes reach ``sink`` as notifications.

    Refuses ``NO_PUSH_CHANNEL`` (no connection key or sink), ``UNAVAILABLE`` (no lane runs) or
    ``SUBSCRIPTION_BUSY`` (the previous update to this connection is still being sent).
    """
    if connection_key is None or sink is None:
        raise MessagingRefused(Reason.NO_PUSH_CHANNEL)
    lane = serve_lane.current()
    if lane is None:
        raise MessagingRefused(Reason.UNAVAILABLE)
    baseline = _status_settings()
    marks = lane.status_feed.subscribe(connection_key, sink)
    if marks is None:
        raise MessagingRefused(Reason.SUBSCRIPTION_BUSY)
    return _add_lanes(baseline, marks) | {"subscribed": True}


def unsubscribe_messaging_status(connection_key: Hashable | None) -> dict[str, Any]:
    """Release the connection's own feed; always answers ``subscribed: false``."""
    lane = serve_lane.current()
    if lane is not None and connection_key is not None:
        lane.status_feed.unsubscribe(connection_key)
    return {"subscribed": False}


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


#: verb -> (tier, service function). The one routing table: the serve's methods, their tiers and the bridge read it.
MESSAGING_VERBS: dict[str, tuple[str, Callable[[Mapping[str, Any], str], dict[str, Any]]]] = {
    "status": (TIER_READ, messaging_status),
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

def run_messaging_verb(op: str, params: Mapping[str, Any] | None, *, by: str) -> dict[str, Any]:
    """Run one verb. Raises :class:`MessagingRefused`; the serve's methods and the bridge both call this."""
    row = MESSAGING_VERBS.get(op)
    if row is None:
        raise MessagingRefused(Reason.INVALID, "op")
    return row[1](dict(params or {}), by)
