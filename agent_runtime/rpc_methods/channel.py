"""``runtime.channel.message``: one inbound platform message from the owner's own external gateway.

Plan ``docs/agent-runtime-harness/planned/external-gateway-namespace-access-2026-11-05.md`` §2 D2–D4
(row ``RT-EXTERNAL-GATEWAY-CHANNEL-MESSAGE-VERB``, owner ruling C 2026-11-05). The gateway owns the
platform side — polling, webhooks, formatting, its bot token; hermes never sees a token. This verb
is one turn on the session owner (``messaging.channel_turn``): the first message of a pair (the proven device,
``channel_key``) makes the bound instance's own chat for it, every later one goes on there. The pair, never the key
alone: two gateways that both call a conversation ``telegram:42`` must not share a transcript. Admission is the
dispatcher's: a channel credential only, bound to the named instance, while the external-access switch is on
(``agent_runtime.messaging.upstream_gateway.gateway_channel``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_or_inline,
    err,
    ok,
)
from agent_runtime.serve_methods import caller_scope
from agent_runtime.serve_methods import method, publish_params

__layer__ = "lanes"

__all__ = ["CHANNEL_MESSAGE_METHOD_PARAMS", "_runtime_channel_message"]

#: The keys this verb honours (the manifest's ``params`` block publishes them).
CHANNEL_MESSAGE_METHOD_PARAMS: tuple[str, ...] = (
    "channel_key", "correlation_id", "persona_instance_id", "sender", "text", "turn_request_id",
)
publish_params({"runtime.channel.message": CHANNEL_MESSAGE_METHOD_PARAMS})
_CHANNEL_KEY_LIMIT = 200
_SENDER_LIMIT = 80


def _refuse(rid: Any, code: int, reason: str, message: str) -> dict:
    return err(rid, code, message, {"reason": reason})


def _channel_param(params: dict, key: str, limit: int) -> str | None:
    value = params.get(key)
    if not isinstance(value, str):
        return None
    text = " ".join(value.split()) if key != "text" else value.strip()
    return text[:limit] if text and (key == "text" or text.isprintable()) else None


@method("runtime.channel.message", tier=TIER_CONSOLE)
def _runtime_channel_message(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Relay ONE platform message to the bound instance's conversation for ``channel_key``.

    Params: ``channel_key`` (the gateway's stable conversation id, e.g. ``telegram:<chat_id>``),
    ``text``, ``turn_request_id`` (required); ``sender`` (shown to the agent as ``<sender>: <text>``),
    ``persona_instance_id`` (must be bound; default the first bound instance), ``correlation_id``.
    ``attachments`` is refused ``channel_attachments_unsupported`` rather than ignored.

    Result: how the turn stands (``messaging.channel_turn``), and ``client_scope`` when the channel was paired with one
    (its conversations list under that account). The same call again tells it later.
    """

    from agent_runtime.messaging import is_channel_caller

    caller = None if context is None else context.caller
    if not is_channel_caller(caller):
        return _refuse(rid, ERR_HANDLER_FAILED, "channel_credential_required",
                       "runtime.channel.message is a channel credential's verb")
    if params.get("attachments"):
        return _refuse(rid, ERR_INVALID_PARAMS, "channel_attachments_unsupported",
                       "attachments are not relayed yet; send text")
    channel_key = _channel_param(params, "channel_key", _CHANNEL_KEY_LIMIT)
    text = _channel_param(params, "text", 100_000)
    if channel_key is None or text is None:
        return _refuse(rid, ERR_INVALID_PARAMS, "invalid_params", "channel_key and text are required strings")
    if not caller.bound_instances:
        return _refuse(rid, ERR_HANDLER_FAILED, "channel_instance_not_bound",
                       "this channel credential is bound to no persona instance")
    instance_id = _channel_param(params, "persona_instance_id", 200) or caller.bound_instances[0]
    return _on_the_session_owner(rid, params, context, instance_id, channel_key, text)


def _on_the_session_owner(rid: Any, params: dict, context: RpcContext, instance_id: str, channel_key: str,
                          text: str) -> dict:
    """The turn on the session owner, off the reader lane: it dials another process."""

    from agent_runtime.messaging import ChannelTurnRefused, channel_turn

    turn_request_id = _channel_param(params, "turn_request_id", _CHANNEL_KEY_LIMIT)
    if turn_request_id is None:
        return _refuse(rid, ERR_INVALID_PARAMS, "invalid_params", "turn_request_id is a required string")
    device_id = context.caller.device_id
    name, client_scope = caller_scope.device_identity(device_id)

    def build() -> dict:
        try:
            told = channel_turn(device_id=device_id, name=name, client_scope=client_scope, instance_id=instance_id,
                                channel_key=channel_key, turn_request_id=turn_request_id,
                                sender=_channel_param(params, "sender", _SENDER_LIMIT), text=text)
        except ChannelTurnRefused as refused:
            return err(rid, ERR_CONFLICT if refused.reason == "turn_request_conflict" else ERR_HANDLER_FAILED,
                       str(refused), {"reason": refused.reason, "retryable": refused.later})
        return ok(rid, {"accepted": True, **told, **({"client_scope": client_scope} if client_scope else {})})

    return defer_or_inline(rid, "runtime.channel.message", context, build)
