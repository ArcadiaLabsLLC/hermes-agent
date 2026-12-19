"""The reads about a workspace, a realm, a board, an operator channel and a workspace's steering.

Moved verbatim from ``reads.py`` (row ``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE``,
which scopes them by the asking account next); ``reads.py``'s module doc and :data:`READ_METHOD_PARAMS` still
describe and publish them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_HANDLER_FAILED, RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.reads import (
    _bad_limit, _bad_param, _detail_read, _id_param, _list_read, _one_item, _params_refused, _row_limit_param,
    _scoped_list_read,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_board_get",
    "_runtime_board_list",
    "_runtime_operator_channel_deliveries_subscribe",
    "_runtime_operator_channel_get",
    "_runtime_operator_channel_list",
    "_runtime_persona_instance_steering",
    "_runtime_realm_get",
    "_runtime_realm_list",
    "_runtime_workspace_get",
    "_runtime_workspace_list",
]


@method("runtime.persona.instance.steering", tier=TIER_READ)
def _runtime_persona_instance_steering(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Who steers whom among one workspace's agents, as Hermes resolves it (and which saved chart set each edge)."""

    method_name = "runtime.persona.instance.steering"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = _id_param(params, "workspace_id", required=True)
    if not good:
        return _bad_param(rid, "workspace_id")

    def read() -> dict:
        from agent_runtime.agents import read_persona_instance_steering

        return {"workspace_id": workspace_id, **read_persona_instance_steering(workspace_id)}

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.workspace.list", tier=TIER_READ)
def _runtime_workspace_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Workspace inventory with scope, completeness, active id and actions. Only an explicit limit cuts it."""

    method_name = "runtime.workspace.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, realm_id = _id_param(params, "realm_id", required=False)
    if not good:
        return _bad_param(rid, "realm_id")
    good, limit = _row_limit_param(params)
    if not good:
        return _bad_limit(rid)

    def read() -> dict | None:
        from agent_runtime.workspaces import read_workspace_list

        return read_workspace_list(realm_id=realm_id, limit=limit)

    if realm_id is None:
        return _list_read(rid, {}, context, method_name, read)  # type: ignore[arg-type]
    return _scoped_list_read(rid, context, method_name, "realm_id", realm_id, read)


@method("runtime.workspace.get", tier=TIER_READ)
def _runtime_workspace_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One workspace's detail and actions."""

    def read(workspace_id: str) -> dict | None:
        from agent_runtime.workspaces import read_workspace

        return read_workspace(workspace_id)

    return _one_item(rid, params, context, "runtime.workspace.get", "workspace", "workspace_id", read)


@method("runtime.realm.list", tier=TIER_READ)
def _runtime_realm_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every realm (archived too) as a lean row, most recently updated first (``limit`` cuts it), the
    active one's id and the default one's."""

    method_name = "runtime.realm.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, limit = _row_limit_param(params)
    if not good:
        return _bad_limit(rid)

    def read() -> dict:
        from agent_runtime.workspaces import read_realm_list

        return read_realm_list(limit=limit)

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.realm.get", tier=TIER_READ)
def _runtime_realm_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One realm's detail and actions."""

    from agent_runtime.serve.rpc.serve_rpc.realm import _request, _run_verb, operator_realm_row

    def read():
        data = _request("get", params, context=context)
        data["realm"] = operator_realm_row(data["realm"], context)
        return data

    return defer_read(rid, "runtime.realm.get", context, lambda: _run_verb(rid, read))


@method("runtime.board.list", tier=TIER_READ)
def _runtime_board_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """A workspace's boards as lean rows (unscoped: the 5 newest), and how many boards would not read."""

    method_name = "runtime.board.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = _id_param(params, "workspace_id", required=False)
    if not good:
        return _bad_param(rid, "workspace_id")

    def read() -> dict:
        from agent_runtime.board import read_board_list

        listing = read_board_list(workspace_id=workspace_id)
        return {"boards": listing.boards, "boards_unreadable": listing.unreadable}

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.board.get", tier=TIER_READ)
def _runtime_board_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One board's detail: the frame's row for it (columns, masked card rows, flags)."""

    method_name = "runtime.board.get"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, board_id = _id_param(params, "board_id", required=True)
    if not good:
        return _bad_param(rid, "board_id")

    def read() -> dict | None:
        from agent_runtime.board import read_board

        return read_board(board_id)

    return _detail_read(rid, context, method_name, "board", "board_id", board_id, read)


@method("runtime.operator.channel.list", tier=TIER_READ, takes_client_scope=False)
def _runtime_operator_channel_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every agent's operator channel as a lean row, in the frame's order (one per agent, so unscoped)."""

    def read() -> dict:
        from agent_runtime.chats import read_operator_channel_list

        return {"channels": read_operator_channel_list()}

    return _list_read(rid, params, context, "runtime.operator.channel.list", read)


@method("runtime.operator.channel.get", tier=TIER_READ)
def _runtime_operator_channel_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One operator channel's detail: the frame's row for it (conversation titles only, trace, warnings)."""

    method_name = "runtime.operator.channel.get"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, channel_id = _id_param(params, "channel_id", required=True)
    if not good:
        return _bad_param(rid, "channel_id")

    def read() -> dict | None:
        from agent_runtime.chats import read_operator_channel

        return read_operator_channel(channel_id)

    return _detail_read(rid, context, method_name, "channel", "channel_id", channel_id, read)


@method("runtime.operator.channel.deliveries.subscribe", tier=TIER_READ)
def _runtime_operator_channel_deliveries_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Watch every operator channel's dispatch deliveries: ``{subscribed}``, then
    ``runtime.operator.channel.deliveries.changed {session_id, persona_instance_id, dispatch_id}`` each time a
    delivery turn is forged into a chat (``dispatch_delivery.forge``); re-read ``runtime.operator.channel.get``.
    ``watch: false`` stops it; a caller with no push channel is refused (``no_push_channel``)."""

    from agent_runtime.running_work import DISPATCH_DELIVERY_SUBSCRIPTIONS, DISPATCH_DELIVERY_WATCH_KEY

    method_name = "runtime.operator.channel.deliveries.subscribe"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    watching = params.get("watch", True)
    if type(watching) is not bool:
        return _bad_param(rid, "watch")
    key = context.connection_key if context is not None else None
    if not watching:
        DISPATCH_DELIVERY_SUBSCRIPTIONS.unwatch(key, DISPATCH_DELIVERY_WATCH_KEY)
        return ok(rid, {"subscribed": False})
    if context is None or not DISPATCH_DELIVERY_SUBSCRIPTIONS.register(key, context.emit, DISPATCH_DELIVERY_WATCH_KEY):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "runtime.operator.channel.get instead.", {"reason": "no_push_channel"})
    return ok(rid, {"subscribed": True})
