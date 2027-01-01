"""Native session capabilities; no session activation or execution."""
import json

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.vocabulary import Refusal
from agent_runtime.chat_history import OperatorConversationRefused
from agent_runtime.chat_history import operator_session_read
from agent_runtime.chat_verbs import (
    chat_level_facts, inspect_operator_permissions, inspect_operator_skills, set_chat_level,
)
from agent_runtime.chat_verbs import operator_model_facts
from agent_runtime.chat_verbs import (
    operator_control_facts,
    operator_approval_facts,
    set_operator_control,
    respond_operator_approval,
)
from agent_runtime.skills import SkillInspectionError
from agent_runtime.serve_methods import RpcContext, defer_answer, defer_or_inline, defer_read, err, is_machine_owner, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import InstancePlaces, access_check, changes, refusal

__layer__ = "lanes"


def chat_in_a_discussion(session_id: str, context: RpcContext | None) -> bool:
    rooms = context.discussions() if context and context.discussions else None
    return rooms is not None and rooms.runs.has_member_chat(session_id)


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


def _inspect_off_reader(rid, params, context, operation, inspect, *, read_lane=False, fence=None):
    """An inspection off the reader thread: on the shared lane, or (``read_lane``) on the read lane —
    only a local, bounded read a person waits on goes there (history recovery); a model list that dials
    a provider, or a write, stays on the shared lane (live 2026-11-23: ``conversation.models`` ran 16 s).
    ``fence`` answers the frame of a caller who may not ask, there too: it may ask the backend."""

    build = lambda: (fence() if fence else None) or _inspect_reply(rid, params, inspect)
    return (defer_read if read_lane else defer_or_inline)(rid, operation, context, build)


@method("runtime.operator.conversation.skills", tier=TIER_CONSOLE)
def skills(rid, params: dict, context: RpcContext | None = None):
    """A chat's skills, by its owner; with no ``session_id``, the list of an agent the caller may read."""
    def fence():
        agent = params.get("persona_instance_id")
        # MUTATION: skip this and test_read_accounts' stranger lists another account's agent.
        return refusal(rid, InstancePlaces(access_check(params, context)).answer(agent), "persona_instance_id", agent)

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.skills",
                               inspect_operator_skills, fence=None if "session_id" in params else fence)


@method("runtime.operator.conversation.permissions", tier=TIER_CONSOLE)
def permissions(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.permissions",
                               inspect_operator_permissions)


def _model_reply(context, answer):
    """``answer`` with its facts as this caller may read them: only the machine owner reads a sign-in's own name."""
    from agent_runtime.serve_methods import is_machine_owner

    # MUTATION: answer ``answer`` for everyone and test_a_paired_device_picks_a_model_beside_neutral_names reddens.
    if context is None or is_machine_owner(context.caller):
        return answer

    def outward(params):
        from agent_runtime.chat_verbs import outward_model_facts

        result = answer(params)
        return {**result, "facts": outward_model_facts(params["persona_instance_id"], result["facts"])}

    return outward


@method("runtime.operator.conversation.models", tier=TIER_CONSOLE)
def models(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.models",
                               _model_reply(context, operator_model_facts))


@method("runtime.operator.conversation.model.select", tier=TIER_CONSOLE)
@changes("persona_instance_id", when=lambda params: params.get("scope") == "agent_default")
def select_model(rid, params: dict, context: RpcContext | None = None):
    from agent_runtime.chat_verbs import select_operator_model

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.model.select",
                               _model_reply(context, select_operator_model))


@method("runtime.operator.conversation.controls", tier=TIER_CONSOLE)
def controls(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.controls", operator_control_facts)


@method("runtime.operator.conversation.control.set", tier=TIER_CONSOLE)
def set_control(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.control.set", set_operator_control)


@method("runtime.operator.conversation.level", tier=TIER_CONSOLE)
def level(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.level", chat_level_facts)


@method("runtime.operator.conversation.level.set", tier=TIER_CONSOLE)
def set_level(rid, params: dict, context: RpcContext | None = None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.level.set", lambda request: set_chat_level(
        request, in_a_discussion=lambda session_id: chat_in_a_discussion(session_id, context)))


@method("runtime.operator.conversation.chrome.connect", tier=TIER_CONSOLE)
def connect_chrome(rid, params: dict, context: RpcContext | None = None):
    """A Chrome of the chat's own, for the person at this computer and nobody else."""
    from agent_runtime.chat_verbs import connect_chat_chrome

    def connect(request):
        # MUTATION: ask for TIER_CONSOLE alone and test_only_this_computers_console_connects' phone starts one.
        if context is None or not is_machine_owner(context.caller):
            raise OperatorConversationRefused("only_on_this_computer")
        return connect_chat_chrome(request, in_a_discussion=lambda session_id: chat_in_a_discussion(session_id, context))

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.chrome.connect", connect)


@method("runtime.operator.conversation.approvals", tier=TIER_CONSOLE)
def approvals(rid, params: dict, context: RpcContext | None = None):
    from agent_runtime.rpc_methods.instance_history import chat_reader_current

    def read(request):
        result = operator_approval_facts(request)
        if context and not chat_reader_current(context.caller, request.get("client_scope")):
            raise OperatorConversationRefused("conversation_owner_changed")
        return result

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.approvals", read,
                               read_lane=True)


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
                list_changes.follow_list_moves()
        else:
            CHAT_APPROVAL_SUBSCRIPTIONS.unwatch(context.connection_key, session_id)
        return {"subscribed": watching, "session_id": session_id}

    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.approvals.subscribe", watch,
                               read_lane=True)


@method("runtime.operator.conversation.approval.respond", tier=TIER_CONSOLE)
def respond_approval(rid, params: dict, context: RpcContext | None = None):
    return defer_answer(rid, "runtime.operator.conversation.approval.respond", context,
                        lambda: _inspect_reply(rid, params, respond_operator_approval))
