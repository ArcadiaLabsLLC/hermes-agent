"""``runtime.channel.message``: one inbound platform message from the owner's own external gateway.

Plan ``docs/agent-runtime-harness/planned/external-gateway-namespace-access-2026-11-05.md`` §2 D2–D4
(row ``RT-EXTERNAL-GATEWAY-CHANNEL-MESSAGE-VERB``, owner ruling C 2026-11-05). The gateway owns the
platform side — polling, webhooks, formatting, its bot token; hermes never sees a token. This verb
owns the runtime side, as two existing doors and nothing new:

1. **Which conversation.** ``(the proven device, channel_key)`` → ONE independent chat root of the
   bound instance, minted by ``runtime.persona.instance.open_chat``'s own ``new_session`` door with
   the idempotency key :func:`gateway_channel.channel_session_key` derives from the PAIR, so the
   first message mints it and every later one replays it. The pair, never the key alone: two
   gateways that both call a conversation ``telegram:42`` must not share a transcript.
2. **The turn.** ``runtime.chat.message``'s own ``perform_chat_turn_from_params`` on that root: the accept-not-
   reply ack, exactly-once on ``turn_request_id``, the reply on the per-request frame lane.

Both are the serve's own engine's. On an install that chats on the session owner
(``install_roots.session_owner_chats``) the same call is one turn there (``messaging.channel_turn``).

The root is stamped in its session meta with ``channel_source: "channel:<device name>"`` and
``channel_key``, and titled with both, so Mission Control lists it among the instance's chats and
says where it came from. Admission is the dispatcher's: a channel credential only, bound to the
named instance, while the external-access switch is on (``agent_runtime.messaging.upstream_gateway.gateway_channel``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.install_roots import session_owner_chats
from agent_runtime.serve import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, RpcContext, defer_or_inline, err, ok
from agent_runtime.serve import caller_scope
from agent_runtime.rpc_methods.chat_refusals import chat_turn_refused
from agent_runtime.serve import method, publish_params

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

    Result: ``runtime.chat.message``'s ack plus ``session_id``, ``persona_instance_id``,
    ``channel_key`` and ``session_created`` (false when the conversation already existed), and
    ``client_scope`` when the channel was paired with one (its conversations list under that account).
    On an install that chats on the session owner: how the turn stands (``messaging.channel_turn``), and the same call
    again tells it later.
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
    if session_owner_chats():
        return _on_the_session_owner(rid, params, context, instance_id, channel_key, text)
    opened = _open_conversation(rid, caller, context.authority, instance_id, channel_key)
    if "error" in opened:
        return opened
    session = opened["result"]
    sender = _channel_param(params, "sender", _SENDER_LIMIT)
    return _send_turn(rid, params, context, session, f"{sender}: {text}" if sender else text, channel_key)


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


def _open_conversation(rid: Any, caller: Any, authority: Any, instance_id: str, channel_key: str) -> dict:
    """Mint-or-replay the (device, channel_key) root through the chats door's channel open."""

    from agent_runtime.messaging import channel_session_key
    from agent_runtime.chats import ChannelChatInstanceMissing, open_channel_chat

    name, client_scope = caller_scope.device_identity(caller.device_id)
    try:
        outcome = open_channel_chat(authority=authority, instance_id=instance_id, channel_key=channel_key,
                                    idempotency_key=channel_session_key(caller.device_id, channel_key),
                                    source=f"channel:{name}", client_scope=client_scope)
    except ChannelChatInstanceMissing:
        return _refuse(rid, ERR_INVALID_PARAMS, "persona_instance_not_found",
                       f"persona instance not found: {instance_id}")
    if outcome.refusal is not None:
        return err(rid, outcome.refusal.wire_code, outcome.refusal.message, outcome.refusal.data)
    return {"result": outcome.result}


def _send_turn(rid: Any, params: dict, context: RpcContext | None, session: dict, message: str,
               channel_key: str) -> dict:
    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
    from agent_runtime.rpc_methods.chat_send_params import perform_chat_turn_from_params

    turn = {
        "turn_request_id": params.get("turn_request_id"),
        "persona_id": session["persona_id"],
        "persona_instance_id": session.get("persona_instance_id"),
        "session_id": session.get("session_id"),
        "message": message,
        **({"correlation_id": params["correlation_id"]} if params.get("correlation_id") else {}),
    }
    outcome = perform_chat_turn_from_params(turn, verb=CHAT_MESSAGE_METHOD,
                                spawn=None if context is None else context.spawn_chat_turn,
                                caller=None if context is None else context.caller)
    if outcome.refusal is not None:
        return chat_turn_refused(rid, outcome.refusal)
    return ok(rid, {
        **outcome.result,
        "session_id": session.get("session_id"),
        "persona_instance_id": session.get("persona_instance_id"),
        "channel_key": channel_key,
        "session_created": session["session_created"],
        **({"client_scope": session["client_scope"]} if session.get("client_scope") else {}),
    })
