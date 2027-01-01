"""``runtime.discussion.*`` — the discussions feature's calls on the authenticated serve method lane.

Each method checks the caller, calls the ``discussions`` door (:mod:`agent_runtime.discussions`) and shapes the
answer: a typed refusal is a branchable reason, never raw exception text. The serve owns the change feed
(``runtime.discussion.changed``), so ``subscribe`` registers its watch here.
"""

from __future__ import annotations

import logging
import sqlite3

from agent_runtime.serve_methods import authorize_call, is_machine_owner
from agent_runtime.chats import ConversationError
from agent_runtime.discussions import (
    DISCUSSION_CONTRACT_VERSION,
    DISCUSSION_METHODS,
    DISCUSSION_PREFIX,
    DefinitionError,
    DiscussionError,
)
from agent_runtime.rpc_methods.account_fence import push_lane
from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS, AskedWatch
from agent_runtime.vocabulary import ACCOUNT_WATCH, TIER_CONSOLE

__layer__ = "lanes"

logger = logging.getLogger(__name__)

def _granted(context, params, operation):
    from agent_runtime.chats import chat_principal_scope, ConversationOwnerError
    from agent_runtime.serve_methods import caller_client_scope

    if not authorize_call(TIER_CONSOLE, context.caller, method=DISCUSSION_PREFIX + operation).ok:
        return False
    principal = getattr(context, "principal", None)
    try:
        if principal is None or principal.peer_install_id is not None:
            return False
        principal.require_live()
        with chat_principal_scope(principal):
            return caller_client_scope(params, context.caller) == principal.client_scope
    except ConversationOwnerError:
        return False


def _subscribe_discussion(rid, params, context, granted, ok, err):
    from agent_runtime.discussions import discussion_subscription

    if context.connection_key is None or context.emit is None:
        return err(rid, -32000, "A push channel is required.", {"reason": "no_push_channel"})
    watch = discussion_subscription(_service(context), params, principal=context.principal, granted=granted)
    watched = ACCOUNT_WATCH if watch.workspace_id is None else watch.workspace_id
    asked = AskedWatch(context.connection_key, watched, push_lane({"client_scope": context.principal.client_scope}, context),
                       watch.reader, hears=lambda check, push, _facts: watch.hears(check, push),
                       ends=watch.workspace_id is not None, wants=watch.wants,
                       console=is_machine_owner(context.caller))
    DISCUSSION_SUBSCRIPTIONS.register(context.connection_key, context.emit, watched, asked)
    try:
        snapshot = watch.baseline()
    except Exception:
        DISCUSSION_SUBSCRIPTIONS.unwatch(context.connection_key, watched, expected=asked)
        raise
    return ok(rid, {"contract_version": DISCUSSION_CONTRACT_VERSION, "subscribed": True,
                    "workspace_id": watch.workspace_id, **snapshot})


def _service(context):
    """The serve's bound discussion service (``RpcContext.discussions``); refused when none is bound."""
    service = context.discussions() if context.discussions is not None else None
    if service is None:
        raise DiscussionError("discussion_service_unavailable")
    return service


def _room_refusal(operation, exc) -> tuple[str, str] | None:
    """The room engine's own typed failure as a sentence and its reason; ``None`` for any other. Its classes are
    imported here, at a failure: the serve's greeting registers these calls and loads no room engine."""
    from gateway.hosted_room_discussion import (
        DiscussionPolicyError, DiscussionReconstructionError, DiscussionValidationError)
    from gateway.hosted_rooms import HostedRoomError
    from persistence.gateway.hosted_rooms import DriverStateError

    if isinstance(exc, DiscussionPolicyError):
        # Room policy raises plain ValueError subclasses that reach reads (run.get / run.active / run.list) outside
        # any command's own refusal handling; told by the BASE, so a future subclass is typed too.
        if isinstance(exc, DiscussionValidationError):
            reason = "discussion_invalid"
        elif isinstance(exc, DiscussionReconstructionError):
            reason = "discussion_unreconstructable"
        else:
            reason = "discussion_policy_refused"
        sentence = "This discussion's state could not be read; reload it."
    elif isinstance(exc, DriverStateError):
        # The hosted-room driver's typed family (lease, task, room-gone conflicts).
        reason = "room_driver_" + type(exc).__name__.removesuffix("Error").lower()
        sentence = "This meeting room changed underneath the request; reload it."
    elif isinstance(exc, HostedRoomError):
        # The hosted-room store itself: typed subclasses name themselves, the rest are one reason.
        reason = getattr(exc, "reason", None) or "room_unavailable"
        sentence = "This meeting room is unavailable; reload it."
    else:
        return None
    logger.warning("Discussion room refused %s: %s", operation, reason)
    return sentence, reason


def register(method, ok, err) -> None:
    for operation, (tier, _required, _optional) in DISCUSSION_METHODS.items():
        def handler(rid, params, context, operation=operation):
            try:
                def granted():
                    return _granted(context, params, operation)

                if not granted():
                    raise DiscussionError("scope_denied")
                if operation == "subscribe":
                    return _subscribe_discussion(rid, params, context, granted, ok, err)
                from agent_runtime.discussions import console_actor_id, execute_discussion, requesting_launcher

                with requesting_launcher(context.launcher_request):
                    result = execute_discussion(_service(context), operation, params,
                                                actor_id=console_actor_id(context.caller),
                                                principal=context.principal, recheck=granted)
                return ok(rid, {"contract_version": DISCUSSION_CONTRACT_VERSION, **result})
            except DefinitionError as exc:
                if exc.field == "definition_id":  # the wire names the id by the verb's own noun
                    exc.field = "preset_id" if operation.startswith("preset.") else "table_id"
                raise
            except ConversationError as exc:
                return err(rid, 4090, "The agent's response could not be confirmed. Check the pending request.",
                           {"reason": str(exc.reason)})
            except sqlite3.Error:
                logger.exception("Discussion storage operation failed: %s", operation)
                return err(rid, -32000, "Discussion storage unavailable; reconcile the original intent before "
                           "retrying.", {"reason": "storage_unavailable"})
            except Exception as exc:
                refused = _room_refusal(operation, exc)
                if refused is None:
                    raise
                sentence, reason = refused
                return err(rid, 4090, sentence, {"reason": reason})
        method(DISCUSSION_PREFIX + operation, tier=tier)(handler)
