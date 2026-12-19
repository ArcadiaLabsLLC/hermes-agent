"""The reads about a workspace, a realm, a board, an operator channel and a workspace's steering.

Each answers only what THE workspace access rule lets the asking reader read (``account_fence``; row
``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE``): a workspace, realm, board or
channel it may not read is answered as a missing one, and a membership that could not be checked is
``membership_unavailable`` (a list: ``complete: false``). An operator channel it may read carries only the chats
the chats' one owner rule opens to its account (``operator_channels.listing``; row
``RT-PKG-A-CHANNEL-READ-FROM-A-PAIRED-DEVICE-CARRIES-ONLY-ITS-ACCOUNTS-CHAT``), and a delivery is pushed only about
such a chat. ``reads.py``'s module doc and :data:`READ_METHOD_PARAMS` describe and publish them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_HANDLER_FAILED, RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.account_fence import InstancePlaces, access_check, refusal
from agent_runtime.serve.rpc.serve_rpc.reads import (
    _bad_limit, _bad_param, _detail_read, _fence, _id_param, _list_read, _one_item, _params_refused,
    _row_limit_param, _scoped_list_read,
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

        check = access_check(params, context)
        # MUTATION: skip this fence and test_read_accounts' stranger reads another account's steering.
        _fence(rid, check.workspace(workspace_id), "workspace_id", workspace_id)
        return {"workspace_id": workspace_id, **read_persona_instance_steering(workspace_id, check=check)}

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

        check = access_check(params, context)
        if realm_id is not None:
            _fence(rid, check.realm(realm_id), "realm_id", realm_id)
        readable = None if check.reader.unbounded else check.readable()
        return read_workspace_list(realm_id=realm_id, limit=limit, readable=readable)

    if realm_id is None:
        return _list_read(rid, {}, context, method_name, read)  # type: ignore[arg-type]
    return _scoped_list_read(rid, context, method_name, "realm_id", realm_id, read)


@method("runtime.workspace.get", tier=TIER_READ)
def _runtime_workspace_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One workspace's detail and actions."""

    def read(workspace_id: str) -> dict | None:
        from agent_runtime.workspaces import read_workspace

        _fence(rid, access_check(params, context).workspace(workspace_id), "workspace_id", workspace_id)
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

        check = access_check(params, context)
        return read_realm_list(limit=limit, readable=None if check.reader.unbounded else check.readable_realms())

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.realm.get", tier=TIER_READ)
def _runtime_realm_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One realm's detail and actions."""

    from agent_runtime.serve.rpc.serve_rpc.realm import _refusal, _request, _run_verb, operator_realm_row

    method_name = "runtime.realm.get"
    # The realm verbs refuse any other key themselves (``invalid_request``); the account rides beside them.
    asked = {key: value for key, value in params.items() if key != "client_scope"} if isinstance(params, dict) else params

    def read():
        data = _request("get", asked, context=context)
        data["realm"] = operator_realm_row(data["realm"], context)
        return data

    def answer() -> dict:
        # The verb checks its params first, as every read does; a realm the reader may not read then answers
        # exactly as one that does not exist.
        reply = _run_verb(rid, read)
        if "result" in reply:
            realm_id = asked["realm_id"]
            frame = refusal(rid, access_check(params, context).realm(realm_id), "realm_id", realm_id,
                            missing=lambda: _refusal(rid, "not_found", "Realm not found."))
            if frame is not None:
                return frame
        return reply

    return defer_read(rid, method_name, context, answer)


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

        check = access_check(params, context)
        if workspace_id is not None:
            _fence(rid, check.workspace(workspace_id), "workspace_id", workspace_id)
        readable = None if check.reader.unbounded or workspace_id is not None else check.readable()
        listing = read_board_list(workspace_id=workspace_id, admits=None if readable is None else readable.admits)
        answer = {"boards": listing.boards, "boards_unreadable": listing.unreadable}
        if readable is not None:
            answer["complete"] = not readable.unknown
        return answer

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

        row = read_board(board_id)
        check = access_check(params, context)
        if row is not None and not check.reader.unbounded:
            # MUTATION: skip this fence and test_read_accounts' stranger reads another account's board.
            _fence(rid, check.placed(row.get("workspace_id") or None), "board_id", board_id)
        return row

    return _detail_read(rid, context, method_name, "board", "board_id", board_id, read)


@method("runtime.operator.channel.list", tier=TIER_READ)
def _runtime_operator_channel_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every agent's operator channel the reader may read, as a lean row, in the frame's order (one per agent)."""

    method_name = "runtime.operator.channel.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused

    def read() -> dict:
        from agent_runtime.chats import read_operator_channel_list
        from agent_runtime.workspaces import Access

        check = access_check(params, context)
        channels = read_operator_channel_list(client_scope=_chat_reader(check))
        if check.reader.unbounded:
            return {"channels": channels}
        places = InstancePlaces(check)
        answers = [places.answer(row.get("persona_instance_id")) for row in channels]
        return {"channels": [row for row, answer in zip(channels, answers) if answer is Access.ALLOWED],
                "complete": not any(answer is Access.UNKNOWN for answer in answers)}

    return _list_read(rid, {}, context, method_name, read)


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

        check = access_check(params, context)
        row = read_operator_channel(channel_id, client_scope=_chat_reader(check))
        if row is not None:
            answer = InstancePlaces(check).answer(row.get("persona_instance_id"))
            _fence(rid, answer, "channel_id", channel_id)
        return row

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
    emit = None if context is None or context.emit is None else _delivery_emit(params, context)
    if emit is None or not DISPATCH_DELIVERY_SUBSCRIPTIONS.register(key, emit, DISPATCH_DELIVERY_WATCH_KEY):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "runtime.operator.channel.get instead.", {"reason": "no_push_channel"})
    return ok(rid, {"subscribed": True})


def _chat_reader(check) -> str | None:
    """The account whose chats a channel read carries (``None``: the operator's, every chat)."""

    return None if check.reader.unbounded else check.reader.scope


def _delivery_emit(params: dict, context: RpcContext):
    """The connection's sink, rechecking at delivery that its reader may read the delivered agent and, under the
    chats' one owner rule, the chat it was delivered into."""

    def emit(frame: dict) -> None:
        from agent_runtime.chats import readable_chat_ids
        from agent_runtime.workspaces import Access

        check, delivered = access_check(params, context), frame["params"]
        if check.reader.unbounded:
            context.emit(frame)
            return
        # MUTATION: send every delivery and test_read_accounts' stranger hears another account's delivery.
        if InstancePlaces(check).answer(delivered.get("persona_instance_id")) is not Access.ALLOWED:
            return
        # MUTATION: drop this arm and test_operator_channel_owner's other account hears a delivery into a chat not its own.
        if delivered.get("session_id") in readable_chat_ids([delivered.get("session_id")], client_scope=check.reader.scope):
            context.emit(frame)

    return emit

