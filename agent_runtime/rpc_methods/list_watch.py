"""``runtime.lists.subscribe``: watches every list Eternia reads by call and pushes which one moved."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import ERR_HANDLER_FAILED, RpcContext, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import list_notice_readable
from agent_runtime.rpc_methods.read_frames import (
    bad_param, client_scope_param, params_refused,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_lists_subscribe",
]


@method("runtime.lists.subscribe", tier=TIER_READ)
def _runtime_lists_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Watch every list Eternia reads by call: ``{subscribed}``, then ``runtime.lists.changed {kind, ...}``
    each time one moves (``serve.list_changes`` names the kinds and their ids); re-read only that list.
    ``watch: false`` stops it; a caller with no push channel is refused (``no_push_channel``). The
    connection hears only of the chats its account (``client_scope``, a paired device's bound one) may read."""

    from agent_runtime.serve import list_changes
    from agent_runtime.serve import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY, watch_as_account

    method_name = "runtime.lists.subscribe"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    watching = params.get("watch", True)
    if type(watching) is not bool:
        return bad_param(rid, "watch")
    key = context.connection_key if context is not None else None
    if not watching:
        LIST_SUBSCRIPTIONS.unwatch(key, LIST_WATCH_KEY)
        return ok(rid, {"subscribed": False})
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")
    from agent_runtime.rpc_methods.instance_history import chat_reader_current, mission_reader_current

    audience = {
        list_changes.ListKind.CHATS: chat_reader_current,
        list_changes.ListKind.MISSIONS: mission_reader_current,
    }

    def emit(frame):
        kind = frame["params"].get("kind")
        check = audience.get(kind)
        if check and not check(context.caller, asker):
            return
        if not list_notice_readable(frame["params"], params, context):
            return
        if kind == list_changes.ListKind.FLOW:
            from agent_runtime.rpc_methods.console_operations import flow_notice

            frame = flow_notice(frame["params"], params, context)
            if frame is None:
                return
        context.emit(frame)

    if context is None or context.emit is None or not watch_as_account(LIST_SUBSCRIPTIONS, key, emit, LIST_WATCH_KEY, asker):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "the lists by call instead.", {"reason": "no_push_channel"})
    # MUTATION: drop this and test_a_workspace_or_realm_write_pushes_a_notice_naming_its_list hears nothing.
    list_changes.hear_store_writes()
    list_changes.follow_list_moves()
    return ok(rid, {"subscribed": True})
