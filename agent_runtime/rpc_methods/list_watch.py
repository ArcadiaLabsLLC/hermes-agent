"""``runtime.lists.subscribe``: watches every list Eternia reads by call and pushes which one moved."""

from __future__ import annotations

from functools import partial
from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import ERR_HANDLER_FAILED, RpcContext, err, is_machine_owner, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import list_notice_access, push_lane, push_reader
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
    from agent_runtime.serve import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY, OWNER_FACT, AskedWatch, account_accepts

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
    from agent_runtime.rpc_methods.instance_history import chat_reader_current
    from agent_runtime.chat_history import StandingReach
    from agent_runtime.workspace_access import Access

    reach = StandingReach()

    def unowned(notice, facts):
        """A chat that records no account: heard as its agent is read."""
        return notice.get("kind") == list_changes.ListKind.CHATS and facts.get(OWNER_FACT, asker) is None

    def hears(check, notice, facts):
        kind = notice.get("kind")
        if kind == list_changes.ListKind.CHATS:
            if not chat_reader_current(context.caller, asker):
                return Access.DENIED, None
            agent = notice.get("persona_instance_id")
            # MUTATION: answer ALLOWED and test_asked_pushes' stranger hears of the team agent's chat.
            asked = agent and unowned(notice, facts) and not check.reader.operator
            return reach.reads(check.reader, agent) if asked else Access.ALLOWED, None
        if kind in (list_changes.ListKind.REALMS, list_changes.ListKind.WORKSPACES, list_changes.ListKind.AGENTS):
            reach.forget()
        if kind == list_changes.ListKind.FLOW:
            from agent_runtime.rpc_methods.console_operations import flow_notice

            return flow_notice(notice, context, check)
        return list_notice_access(check, notice), None

    if context is None or not LIST_SUBSCRIPTIONS.register(key, context.emit, LIST_WATCH_KEY, AskedWatch(
            key, LIST_WATCH_KEY, push_lane(params, context), partial(push_reader, params, context), hears=hears, ends=False,
            wants=account_accepts(asker), console=is_machine_owner(context.caller),
            # MUTATION: leave it out and test_asked_pushes' chat notice waits behind the workspace's ask.
            here=lambda notice, facts: notice.get("kind") == list_changes.ListKind.CHATS and not unowned(notice, facts))):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "the lists by call instead.", {"reason": "no_push_channel"})
    # MUTATION: drop this and test_a_workspace_or_realm_write_pushes_a_notice_naming_its_list hears nothing.
    list_changes.hear_store_writes()
    list_changes.follow_list_moves()
    return ok(rid, {"subscribed": True})
