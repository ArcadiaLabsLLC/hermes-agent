"""Native session capabilities; no session activation or execution."""
import json

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.vocabulary import Refusal
from agent_runtime.chats import OperatorConversationRefused
from agent_runtime.chats import operator_session_read
from agent_runtime.chat_views import (
    inspect_operator_memory,
    inspect_operator_settings,
    inspect_operator_skills,
    inspect_operator_permissions,
)
from agent_runtime.chat_verbs import operator_model_facts, operator_selected_model_facts
from agent_runtime.chat_verbs import (
    operator_control_facts,
    operator_approval_facts,
    set_operator_control,
    respond_operator_approval,
)
from agent_runtime.skills import SkillInspectionError
from agent_runtime.serve import RpcContext, defer_or_inline, defer_read, err, ok
from agent_runtime.serve import method
from agent_runtime.rpc_methods.account_fence import changes

__layer__ = "lanes"


def _inspect_reply(rid, params, inspect):
    try:
        result = inspect(params)
        if len(json.dumps(result, ensure_ascii=True)) > 900 * 1024:
            return err(rid, 4130, "This information is too large to display.",
                       {"reason": "response_too_large"})
        return ok(rid, result)
    except SkillInspectionError as exc:
        return err(rid, 4090, "This conversation's information is unavailable.", {"reason": exc.reason})
    except Refusal:
        raise
    except Exception as exc:
        return err(rid, 4090, "This conversation's information could not be read.",
                   {"reason": "inspection_failed", "error_class": type(exc).__name__})


def _inspect_off_reader(rid, params, context, operation, inspect, *, read_lane=False):
    """An inspection off the reader thread: on the shared lane, or (``read_lane``) on the read lane —
    only a local, bounded read a person waits on goes there (history recovery); a model list that dials
    a provider, or a write, stays on the shared lane (live 2026-11-23: ``conversation.models`` ran 16 s)."""

    build = lambda: _inspect_reply(rid, params, inspect)
    return (defer_read if read_lane else defer_or_inline)(rid, operation, context, build)


@method("runtime.operator.conversation.settings", tier=TIER_CONSOLE)
def settings(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.settings",
                               inspect_operator_settings)


@method("runtime.operator.conversation.skills", tier=TIER_CONSOLE)
def skills(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.skills",
                               inspect_operator_skills)


@method("runtime.operator.conversation.permissions", tier=TIER_CONSOLE)
def permissions(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.permissions",
                               inspect_operator_permissions)


@method("runtime.operator.conversation.models", tier=TIER_CONSOLE)
def models(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.models",
                               operator_model_facts)


@method("runtime.operator.conversation.model.facts", tier=TIER_CONSOLE)
def model_facts(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.model.facts",
                               operator_selected_model_facts)


@method("runtime.operator.conversation.model.select", tier=TIER_CONSOLE)
@changes("persona_instance_id", when=lambda params: params.get("scope") == "agent_default")
def select_model(rid, params: dict, context: RpcContext | None = None):
    from agent_runtime.chat_verbs import select_model_and_rewarm
    from agent_runtime.app_functions import launcher_link_of

    link = launcher_link_of(context.launcher_request if context is not None else None)
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.model.select",
                               lambda request: select_model_and_rewarm(request, launcher_link=link))


@method("runtime.operator.conversation.controls", tier=TIER_CONSOLE)
def controls(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.controls", operator_control_facts)


@method("runtime.operator.conversation.control.set", tier=TIER_CONSOLE)
def set_control(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.control.set", set_operator_control)


@method("runtime.operator.conversation.approvals", tier=TIER_CONSOLE)
def approvals(rid, params: dict, context: RpcContext | None = None):
    from agent_runtime.rpc_methods.instance_history import chat_reader_current

    def read(request):
        result = operator_approval_facts(request)
        if context and not chat_reader_current(context.caller, request.get("client_scope")):
            raise OperatorConversationRefused("conversation_owner_changed")
        return result

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.approvals", read)


@method("runtime.operator.conversation.approvals.subscribe", tier=TIER_CONSOLE)
def watch_approvals(rid, params: dict, context: RpcContext | None = None):
    """Watch changes to the exact conversation this caller can inspect."""
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS
    from agent_runtime.serve import list_changes

    def watch(request):
        session_id, watching = request.get("session_id"), request.get("watch", True)
        if not isinstance(session_id, str) or not session_id or type(watching) is not bool:
            raise OperatorConversationRefused("invalid_approval_subscription")
        if context is None or context.connection_key is None or context.emit is None:
            raise OperatorConversationRefused("no_push_channel")
        if watching:
            with operator_session_read(request):
                from agent_runtime.rpc_methods.instance_history import chat_reader_current

                def emit(frame):
                    if chat_reader_current(context.caller, request.get("client_scope")):
                        context.emit(frame)

                CHAT_APPROVAL_SUBSCRIPTIONS.register(context.connection_key, emit, session_id)
                list_changes.follow_chat_moves()
        else:
            CHAT_APPROVAL_SUBSCRIPTIONS.unwatch(context.connection_key, session_id)
        return {"subscribed": watching, "session_id": session_id}

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.approvals.subscribe", watch)


@method("runtime.operator.conversation.approval.respond", tier=TIER_CONSOLE)
def respond_approval(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.approval.respond", respond_operator_approval)


@method("runtime.operator.conversation.memory", tier=TIER_CONSOLE)
def memory(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.memory", inspect_operator_memory)
