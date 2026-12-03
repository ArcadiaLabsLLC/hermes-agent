"""``runtime.persona.instance.list`` / ``runtime.persona.list`` / ``runtime.workspace.list`` /
``runtime.realm.list`` — the frame's lists, each its own call; and the lean, scoped list
calls with their detail verbs (boards, chats, operator channels, the identity lookup).

Eternia reads each fact with one call instead of the whole snapshot frame (owner
2026-12-03: "make sure we are doing rpc too not reading from the big frame"). Each
answer is built by the SAME domain function the frame's section calls, so a call
and the frame carry equal rows:

========================== ===================================== ==========================================
method                     result                                builder
========================== ===================================== ==========================================
runtime.persona.instance   ``{persona_instances: [row]}`` — the  ``persona_assignments.roster.
.list                      frame's ``persona_instances`` values  read_persona_instance_rows``
                           in order
runtime.persona.list       ``{agents, available_personas}``      ``persona_templates.listing.
                                                                 read_persona_list``
runtime.workspace.list     ``{workspaces, active_workspace_id}`` ``store.listing.read_workspace_list``
runtime.realm.list         ``{realms, active_realm_id,           ``store.listing.read_realm_list``
                           default_realm_id}``
========================== ===================================== ==========================================

**Lean, scoped list calls** (owner 2026-12-03: "it should return just the instance ids
with a quick reminder of an instances properties to pull if need be / typically you'd
just get the list of a workspace not every single instance / as for the others same
jist"; and "i'd add the recent 5 ids because it's like a random pull i don't know what im
doing request, since you'd hone in by workspace"). Each row is the id and the few fields
a list shows, built off the frame's own row for that id; the rest is the detail call.
With no scope a scoped list answers its 5 most recent rows, never everything:

================================ ============================================ ==========================================
method (params)                  result                                       builder
================================ ============================================ ==========================================
runtime.board.list               ``{boards: [{board_id, workspace_id, title,  ``board_store.summary.read_board_list``
(``workspace_id?``)              revision, updated_at, orphaned}],
                                 boards_unreadable}`` — the workspace's
                                 boards; unscoped, the 5 newest
runtime.board.get                ``{board}`` — the frame's board row          ``board_store.summary.read_board``
(``board_id``)                   (columns, masked card rows, flags)
runtime.persona.chat.list        ``{chats: [{session_id, persona_instance_id, ``persona_chat_history.chat_list.
(``persona_instance_id?``)       title, state, updated_at, clarify_token}]}`` read_persona_chat_list``
                                 newest first — the agent's chats;
                                 unscoped, the 5 newest; one chat's turns
                                 are ``runtime.persona.chat.history``
runtime.operator.channel.list    ``{channels: [{channel_id,                   ``operator_channels.listing.
                                 persona_instance_id, persona_id, session_id, read_operator_channel_list``
                                 display_name, state, conversation_status}]}``
                                 — one per agent, so unscoped
runtime.operator.channel.get     ``{channel}`` — the frame's channel row      ``operator_channels.listing.
(``channel_id``)                                                              read_operator_channel``
runtime.persona.instance.resolve ``{canonical: {id: canonical_id}}`` — each   ``persona_assignments.
(``persona_instance_ids``)       asked id looked up in the frame's            identity_lookup.
                                 ``identity_map`` (itself when no alias)      resolve_persona_instance_ids``
================================ ============================================ ==========================================

An unknown ``board_id`` / ``channel_id`` is ``not_found`` (4001). The honoured params
are :data:`READ_METHOD_PARAMS`, published in the manifest's ``params`` block; any other
key, or a value of the wrong type, is ``invalid_params``.

Tier ``read``; the four frame lists take no params (any is refused ``invalid_params``). All answer on the read
lane; read-only (``runtime.persona.list`` admits new local profiles first, as a frame
build does). A failed read is ``handler_failed`` with ``error_class`` only. This module
imports nothing under ``agent_runtime.snapshot`` (plan
``docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.call_authorization import TIER_READ
from agent_runtime.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "READ_METHOD_PARAMS",
    "_runtime_board_get",
    "_runtime_board_list",
    "_runtime_operator_channel_get",
    "_runtime_operator_channel_list",
    "_runtime_persona_chat_list",
    "_runtime_persona_instance_list",
    "_runtime_persona_instance_resolve",
    "_runtime_persona_list",
    "_runtime_realm_list",
    "_runtime_workspace_list",
]


def _list_read(rid: Any, params: dict, context: RpcContext | None, method_name: str, read: Callable[[], dict]) -> dict:
    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_params"})

    def answer() -> dict:
        from agent_runtime.resolution import runtime_resolution_scope
        from agent_runtime.serde import to_jsonable

        try:
            with runtime_resolution_scope():
                result = read()
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(
                rid,
                ERR_HANDLER_FAILED,
                f"{method_name} failed",
                {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__},
            )
        return ok(rid, to_jsonable(result))

    return defer_read(rid, method_name, context, answer)


@method("runtime.persona.instance.list", tier=TIER_READ)
def _runtime_persona_instance_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every agent instance the roster offers, as the frame's ``persona_instances`` rows."""

    def read() -> dict:
        from agent_runtime.persona_assignments.roster import read_persona_instance_rows

        return {"persona_instances": read_persona_instance_rows()}

    return _list_read(rid, params, context, "runtime.persona.instance.list", read)


@method("runtime.persona.list", tier=TIER_READ)
def _runtime_persona_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The agent templates with readiness, as the frame's ``agents`` and ``available_personas``."""

    def read() -> dict:
        from agent_runtime.persona_templates.listing import read_persona_list

        return read_persona_list()

    return _list_read(rid, params, context, "runtime.persona.list", read)


@method("runtime.workspace.list", tier=TIER_READ)
def _runtime_workspace_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every workspace (archived too) and the active one, as the frame carries them."""

    def read() -> dict:
        from agent_runtime.store.listing import read_workspace_list

        return read_workspace_list()

    return _list_read(rid, params, context, "runtime.workspace.list", read)


@method("runtime.realm.list", tier=TIER_READ)
def _runtime_realm_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every realm (archived too), the active one and the default one, as the frame carries them."""

    def read() -> dict:
        from agent_runtime.store.listing import read_realm_list

        return read_realm_list()

    return _list_read(rid, params, context, "runtime.realm.list", read)


#: The honoured ``params`` of the lean list and detail calls, published in the manifest's ``params`` block.
READ_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.board.list": ("workspace_id",),
    "runtime.board.get": ("board_id",),
    "runtime.persona.chat.list": ("persona_instance_id",),
    "runtime.operator.channel.get": ("channel_id",),
    "runtime.persona.instance.resolve": ("persona_instance_ids",),
}

_ID_LIMIT = 200


def _id_param(params: dict, key: str, *, required: bool) -> tuple[bool, str | None]:
    """``(ok, value)``: *key* absent (when optional) or a non-blank id string of at most 200 characters."""

    value = params.get(key)
    if value is None:
        return (not required, None)
    # MUTATION: drop the type arm and test_a_lean_call_refuses_a_bad_param reddens.
    if not isinstance(value, str) or not value.strip() or len(value) > _ID_LIMIT:
        return (False, None)
    return (True, value)


def _params_refused(rid: Any, method_name: str, params: dict) -> dict | None:
    if set(params) - set(READ_METHOD_PARAMS[method_name]):
        return err(rid, ERR_INVALID_PARAMS, f"{method_name} takes only {', '.join(READ_METHOD_PARAMS[method_name])}.",
                   {"reason": "invalid_params"})
    return None


def _bad_param(rid: Any, key: str) -> dict:
    return err(rid, ERR_INVALID_PARAMS, f"{key} must be a non-empty id string.", {"reason": "invalid_params", "param": key})


def _not_found(rid: Any, key: str, value: str) -> dict:
    return err(rid, ERR_NOT_FOUND, f"No such {key.removesuffix('_id')}.", {"reason": "not_found", key: value})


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
        from agent_runtime.board_store.summary import read_board_list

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
        from agent_runtime.board_store.summary import read_board

        return read_board(board_id)

    return _detail_read(rid, context, method_name, "board", "board_id", board_id, read)


@method("runtime.persona.chat.list", tier=TIER_READ)
def _runtime_persona_chat_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """An agent's chats as lean rows, newest first (unscoped: the 5 newest of every agent's)."""

    method_name = "runtime.persona.chat.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, instance_id = _id_param(params, "persona_instance_id", required=False)
    if not good:
        return _bad_param(rid, "persona_instance_id")

    def read() -> dict:
        from agent_runtime.persona_chat_history.chat_list import read_persona_chat_list

        return {"chats": read_persona_chat_list(persona_instance_id=instance_id)}

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.operator.channel.list", tier=TIER_READ)
def _runtime_operator_channel_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every agent's operator channel as a lean row, in the frame's order (one per agent, so unscoped)."""

    def read() -> dict:
        from agent_runtime.operator_channels.listing import read_operator_channel_list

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
        from agent_runtime.operator_channels.listing import read_operator_channel

        return read_operator_channel(channel_id)

    return _detail_read(rid, context, method_name, "channel", "channel_id", channel_id, read)


@method("runtime.persona.instance.resolve", tier=TIER_READ)
def _runtime_persona_instance_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Each asked instance id -> its canonical id, looked up in the frame's ``identity_map``."""

    from agent_runtime.persona_assignments.identity_lookup import MAX_RESOLVE_IDS

    method_name = "runtime.persona.instance.resolve"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    ids = params.get("persona_instance_ids")
    if (not isinstance(ids, list) or not ids or len(ids) > MAX_RESOLVE_IDS
            or not all(isinstance(item, str) and item.strip() and len(item) <= _ID_LIMIT for item in ids)):
        return err(rid, ERR_INVALID_PARAMS, f"persona_instance_ids must be 1-{MAX_RESOLVE_IDS} id strings.",
                   {"reason": "invalid_params", "param": "persona_instance_ids"})

    def read() -> dict:
        from agent_runtime.persona_assignments.identity_lookup import resolve_persona_instance_ids

        return {"canonical": resolve_persona_instance_ids(ids)}

    return _list_read(rid, {}, context, method_name, read)


def _detail_read(rid: Any, context: RpcContext | None, method_name: str, field: str, key: str, value: str,
                 read: Callable[[], dict | None]) -> dict:
    """:func:`_list_read` for one item: ``{field: row}``, or ``not_found`` (4001) when *read* finds none."""

    def answer() -> dict:
        from agent_runtime.resolution import runtime_resolution_scope
        from agent_runtime.serde import to_jsonable

        try:
            with runtime_resolution_scope():
                row = read()
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(
                rid,
                ERR_HANDLER_FAILED,
                f"{method_name} failed",
                {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__},
            )
        if row is None:
            # MUTATION: answer ``{field: None}`` here and test_an_unknown_id_is_not_found reddens.
            return _not_found(rid, key, value)
        return ok(rid, {field: to_jsonable(row)})

    return defer_read(rid, method_name, context, answer)
