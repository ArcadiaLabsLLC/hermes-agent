"""``runtime.discussion.*`` — the discussions feature's calls on the authenticated serve method lane.

Each method checks the caller, calls the ``discussions`` door (:mod:`agent_runtime.discussions`) and shapes the
answer: a typed refusal is a branchable reason, never raw exception text. The serve owns the change feed
(``runtime.discussion.changed``), so ``subscribe`` registers its watch here.
"""

from __future__ import annotations

import logging
import sqlite3

from gateway.hosted_room_discussion import DiscussionPolicyError, DiscussionReconstructionError, DiscussionValidationError
from gateway.hosted_rooms import HostedRoomError
from persistence.gateway.hosted_rooms import DriverStateError

from agent_runtime.chat_tools import authorize_call
from agent_runtime.chats import ConversationError
from agent_runtime.discussions import (
    DISCUSSION_CONTRACT_VERSION,
    DISCUSSION_METHODS,
    DISCUSSION_PREFIX,
    DefinitionError,
    DiscussionError,
    console_actor_id,
    discussion_subscription,
    execute_discussion,
    requesting_launcher,
)
from agent_runtime.serve.socket.serve_workspace_subscriptions import DISCUSSION_SUBSCRIPTIONS
from agent_runtime.vocabulary import TIER_CONSOLE

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: A table edit that lost a race answers 4090 (reload and retry); any other definition refusal is bad params.
_DEFINITION_CONFLICTS = frozenset({"stale_revision", "stale_preset_revision", "definition_deleted", "table_busy"})


def _service(context):
    """The serve's bound discussion service (``RpcContext.discussions``); refused when none is bound."""
    service = context.discussions() if context.discussions is not None else None
    if service is None:
        raise DiscussionError("discussion_service_unavailable")
    return service


def register(method, ok, err) -> None:
    for operation, (tier, _required, _optional) in DISCUSSION_METHODS.items():
        def handler(rid, params, context, operation=operation):
            try:
                account_access = authorize_call(TIER_CONSOLE, context.caller,
                                                method=DISCUSSION_PREFIX + operation).ok
                if operation == "subscribe":
                    watch = discussion_subscription(_service(context), params, account_access=account_access)
                    if not DISCUSSION_SUBSCRIPTIONS.register(context.connection_key, context.emit,
                                                             watch.workspace_id, watch.accepts):
                        return err(rid, -32000, "runtime.discussion.subscribe needs a connection that can be pushed "
                                   "to; read runtime.discussion.run.active instead.", {"reason": "no_push_channel"})
                    return ok(rid, {"contract_version": DISCUSSION_CONTRACT_VERSION, "subscribed": True,
                                    "workspace_id": watch.workspace_id, "runs": watch.runs()})
                with requesting_launcher(context.launcher_request):
                    result = execute_discussion(_service(context), operation, params,
                                                actor_id=console_actor_id(context.caller),
                                                account_access=account_access)
                return ok(rid, {"contract_version": DISCUSSION_CONTRACT_VERSION, **result})
            except DefinitionError as exc:
                code = 4090 if exc.reason in _DEFINITION_CONFLICTS else -32602
                return err(rid, code, str(exc), {"reason": exc.reason, "field": exc.field, **exc.details})
            except DiscussionError as exc:
                return err(rid, 4090, str(exc), {"reason": exc.reason, **exc.details})
            except ConversationError as exc:
                return err(rid, 4090, "The agent's response could not be confirmed. Check the pending request.",
                           {"reason": str(exc.reason)})
            except DiscussionPolicyError as exc:
                # Room policy raises plain ValueError subclasses that reach reads (run.get / run.active /
                # run.list) outside any command's own refusal handling; caught at the BASE, so a future
                # subclass is typed too.
                if isinstance(exc, DiscussionValidationError):
                    reason = "discussion_invalid"
                elif isinstance(exc, DiscussionReconstructionError):
                    reason = "discussion_unreconstructable"
                else:
                    reason = "discussion_policy_refused"
                logger.warning("Discussion policy refused %s: %s", operation, reason)
                return err(rid, 4090, "This discussion's state could not be read; reload it.", {"reason": reason})
            except DriverStateError as exc:
                # The hosted-room driver's typed family (lease, task, room-gone conflicts).
                reason = "room_driver_" + type(exc).__name__.removesuffix("Error").lower()
                logger.warning("Hosted room driver refused %s: %s", operation, reason)
                return err(rid, 4090, "This meeting room changed underneath the request; reload it.",
                           {"reason": reason})
            except HostedRoomError as exc:
                # The hosted-room store itself: typed subclasses name themselves, the rest are one reason.
                reason = getattr(exc, "reason", None) or "room_unavailable"
                logger.warning("Hosted room refused %s: %s", operation, reason)
                return err(rid, 4090, "This meeting room is unavailable; reload it.", {"reason": reason})
            except sqlite3.Error:
                logger.exception("Discussion storage operation failed: %s", operation)
                return err(rid, -32000, "Discussion storage unavailable; reconcile the original intent before "
                           "retrying.", {"reason": "storage_unavailable"})
        method(DISCUSSION_PREFIX + operation, tier=tier)(handler)
