"""The operator-authorized native conversation directory."""
from agent_runtime.serve.authorization.decision import authorize_call
from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chats import ConversationOwnerError, MissionRefused, list_missions
from agent_runtime.chats import (
    CONVERSATION_LIST_METHOD, InstanceHistoryRefused, list_instance_conversations,
)
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method, method_tier

__layer__ = "lanes"

#: The read a listed row opens through. Whether THIS caller may make it is the front-door gate's
#: own answer for that verb (one owner), never a second rule here.
_ROW_READ_METHOD = "runtime.persona.chat.history"


# The agent's existing chats (RT-FU-A-LOOK-COMPUTER-LISTS-THE-PHONES-EXISTING-CHATS, owner "rest as
# reccomended" 2026-11-22).
@method(CONVERSATION_LIST_METHOD, tier=TIER_CONSOLE)
def list_conversations(rid, params: dict, context: RpcContext | None = None):
    caller = context.caller if context is not None else None
    return defer_read(rid, CONVERSATION_LIST_METHOD, context, lambda: _list_reply(rid, params, caller))


def _list_reply(rid, params, caller=None):
    try:
        return ok(rid, _for_caller(list_instance_conversations(params), caller))
    except (InstanceHistoryRefused, ConversationOwnerError) as exc:
        return err(rid, 4090, "Conversations could not be loaded.", {"reason": str(exc)})


@method("runtime.mission.list", tier=TIER_CONSOLE)
def missions(rid, params: dict, context: RpcContext | None = None):
    caller = context.caller if context else None

    def read():
        try:
            if not row_readable_by(caller):
                raise MissionRefused("scope_denied")
            result = list_missions(params)
            if not mission_reader_current(caller, result_scope=params.get("client_scope")):
                raise MissionRefused("scope_denied")
            return ok(rid, result)
        except MissionRefused as exc:
            return err(rid, exc.code, "Mission read refused.",
                       {"reason": exc.reason, "complete": False, "fresh": False})

    return defer_read(rid, "runtime.mission.list", context, read)


def mission_reader_current(caller, result_scope):
    return authorize_call(TIER_CONSOLE, caller, method="runtime.mission.list").ok and chat_reader_current(
        caller, result_scope)


def chat_reader_current(caller, result_scope):
    """Recheck transcript authority and device binding when delivering a scoped answer or notice."""
    from agent_runtime.serve.rpc.serve_rpc.caller_scope import caller_client_scope
    from agent_runtime.vocabulary import CALLER_DEVICE

    if not row_readable_by(caller):
        return False
    if getattr(caller, "kind", None) != CALLER_DEVICE:
        return True
    try:
        return caller_client_scope({}, caller) == result_scope
    except ConversationOwnerError:
        return False


def _for_caller(page: dict, caller) -> dict:
    """The page as *caller* may see it: ``readable`` says whether this caller may read a row's transcript
    (``openable`` says whether it may OPEN it, as its owner)."""

    readable = row_readable_by(caller)
    for row in page.get("conversations", ()):
        row["readable"] = readable
    return page


def row_readable_by(caller) -> bool:
    """Whether *caller* may read a listed chat's history: the gate's answer, asked of the gate."""

    # MUTATION: answer True here and test_readable_is_the_gates_answer_for_the_history_read reddens.
    return authorize_call(method_tier(_ROW_READ_METHOD), caller, method=_ROW_READ_METHOD).ok
