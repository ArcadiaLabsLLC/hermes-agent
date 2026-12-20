"""Observation and continuation of an existing operator conversation."""
from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
from agent_runtime.serve.rpc.serve_rpc.chat_send_params import perform_chat_turn_from_params
from agent_runtime.chats import (
    OperatorConversationRefused, read_operator_conversation,
    operator_conversation_status, validate_operator_conversation,
)
from agent_runtime.chat_turn import start_status, stop_operator_execution
from agent_runtime.chat_turn import ChatTurnReservationError
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"


# The Agent Console's attach read of an operator conversation: it answers a turn's clarify token and
# execution ids, which only a chat verb can use, so it is console tier like them.
@method("runtime.operator.conversation.read", tier=TIER_CONSOLE)
def read(rid, params: dict, context: RpcContext | None = None) -> dict:
    return defer_read(rid, "runtime.operator.conversation.read", context, lambda: _read_operator_reply(rid, params, context))


def _read_operator_reply(rid, params: dict, context: RpcContext | None) -> dict:
    try:
        return ok(rid, read_operator_conversation(params,
                  can_interrupt=context is not None and context.interrupt_operator is not None))
    except (OperatorConversationRefused, ChatTurnReservationError) as exc:
        reason = exc.reason if isinstance(exc, OperatorConversationRefused) else exc.code
        return err(rid, 4090, "This conversation could not be attached.", {"reason": reason})


@method("runtime.operator.conversation.message", tier=TIER_CONSOLE)
def message(rid, params: dict, context: RpcContext | None = None) -> dict:
    try:
        validate_operator_conversation(params)
    except OperatorConversationRefused as exc:
        return err(rid, 4090, "The conversation changed. Nothing was sent.", {"reason": exc.reason})
    # Never accept a request to replace the conversation behind the attachment.
    if params.get("new_session") or params.get("kill_active"):
        return err(rid, -32602, "An attachment cannot replace its conversation.", {"reason": "replace_not_allowed"})
    # A first send's ``start`` picks a chat; an attachment already has one.
    if "start" in params:
        return err(rid, -32602, "An attachment already names its conversation.", {"reason": "start_not_allowed"})
    outcome = perform_chat_turn_from_params(params, verb=CHAT_MESSAGE_METHOD,
                                spawn=None if context is None else context.spawn_chat_turn)
    if outcome.refusal is not None:
        from agent_runtime.serve.rpc.serve_rpc.chat_refusals import chat_turn_refused

        return chat_turn_refused(rid, outcome.refusal)
    return ok(rid, outcome.result)


@method("runtime.operator.conversation.stop", tier=TIER_CONSOLE)
def stop(rid, params: dict, context: RpcContext | None = None) -> dict:
    if context is None or context.interrupt_operator is None:
        return err(rid, 4090, "Stop is unavailable on this connection.", {"reason": "control_unavailable"})
    try:
        validate_operator_conversation(params)
        from agent_runtime.running_work import cancel_turn_dispatches

        return ok(rid, stop_operator_execution(params["session_id"], params.get("turn_request_id"),
                                               cancel_dispatches=cancel_turn_dispatches))
    except (OperatorConversationRefused, ChatTurnReservationError) as exc:
        reason = exc.reason if isinstance(exc, OperatorConversationRefused) else exc.code
        return err(rid, 4090, "This turn could not be stopped.", {"reason": reason})


@method("runtime.operator.conversation.status", tier=TIER_CONSOLE)
def status(rid, params: dict, context: RpcContext | None = None) -> dict:
    """Read the named execution receipt without loading its transcript or stopping it.

    Without ``session_id``: a first send's status by ``turn_request_id`` alone, before its client knows
    the chat (``chat_turn.start_status``: ``{turn_request_id, install_id?, client_scope}``)."""
    try:
        if not params.get("session_id"):
            return ok(rid, start_status(params))
        return ok(rid, operator_conversation_status(params))
    except (OperatorConversationRefused, ChatTurnReservationError) as exc:
        reason = exc.reason if isinstance(exc, OperatorConversationRefused) else exc.code
        return err(rid, 4090, "This turn's status could not be read.", {"reason": reason})
