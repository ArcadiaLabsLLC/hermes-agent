"""The read-tier calls' shared frame: their honoured params, id and scope readers, and list/detail answers.

The lean, scoped list calls Eternia reads each screen's facts with, and their detail verbs, are answered
by ``agent_reads``, ``chat_reads``, ``prompt_reads``, ``list_watch`` and ``workspace_reads``.


Eternia reads each fact with one call instead of the whole snapshot frame (owner
2026-12-03: "make sure we are doing rpc too not reading from the big frame"). Each
answer is built by the domain module the frame's section builds its rows in, so a lean
row's shared fields agree with detail. Revision 12 adds read-only decisions outside the frame.

**Lean, scoped list calls** (owner 2026-12-03: "it should return just the instance ids
with a quick reminder of an instances properties to pull if need be / typically you'd
just get the list of a workspace not every single instance / as for the others same
jist"; and "i'd add the recent 5 ids because it's like a random pull i don't know what im
doing request, since you'd hone in by workspace"). Each row is the id and the few fields
a list shows, built off the frame's own row for that id; the rest is the detail call.
The workspace inventory defaults to every row. Other defaults appear below.

================================ ============================================ ==========================================
method (params)                  result                                       builder
================================ ============================================ ==========================================
runtime.persona.instance.list    ``{persona_instances: [{                     ``persona_assignments.roster.
(``workspace_id?`` or            persona_instance_id, persona_id, role,       read_persona_instance_list``
``realm_id?``,                   profile_id, loaded_chat_session_id,
``client_scope?``)               display_name, state,
                                 effective_model, character_assignment,
                                 workspace_id, updated_at, address,
                                 working}]}`` — ``working`` is Hermes'
                                 busy verdict (active lane or a chat turn
                                 in flight); ``.subscribe``
                                 (``workspace_id``, ``client_scope?``)
                                 answers the same plus
                                 ``subscribed`` and pushes
                                 ``runtime.persona.instance.changed``;
                                 one row per agent, by canonical id; the
                                 workspace's agents in the frame's order;
                                 by ``realm_id``, the agents of every one
                                 of that realm's workspaces (an unknown
                                 realm is ``not_found``); unscoped, the 5
                                 most recently updated;
                                 ``loaded_chat_session_id`` is null unless
                                 the caller's account may read that chat;
                                 the full row is ``runtime.persona.instance.detail``
                                 ``{instance_id}``'s ``persona_instance`` (the
                                 canonical id or an alias of it)
runtime.persona.list             ``{agents: [{persona_id, display_name,       ``persona_templates.listing.
                                 profile_readiness, home_agent,               read_persona_list_with_new_profiles``
                                 gateway_running, placements}],
                                 available_personas: [{persona_id,
                                 display_name, profile_readiness,
                                 gateway_running, placements}],
                                 unlisted_instances}`` — few
                                 templates, so unscoped; a placement is
                                 ``{persona_instance_id, workspace_id}``
                                 (canonical id; workspace null: placed
                                 nowhere), an unlisted instance adds
                                 ``persona_id``
runtime.persona.get              ``{persona}`` — the frame's template row     ``persona_templates.listing.
(``persona_id``)                 (missing skills / MCP servers, tool scalars) read_persona_template``
runtime.workspace.list           ``{workspaces: [{id, name, realm_id,         ``workspace_lists.read_workspace_list``
(``realm_id?``, ``limit?``)      archived, last_activity_at, agents,
                                 isolation, repo_slots, actions}],
                                 active_workspace_id, scope, complete}``
                                 — the realm's
                                 workspaces, archived too, most recently
                                 used first (``last_activity_at`` null
                                 last); unscoped, every workspace (an
                                 account's: those it may read, scope
                                 ``account``)
runtime.workspace.get            ``{workspace}`` — the frame's workspace row  ``workspace_lists.read_workspace``
(``workspace_id``)
runtime.realm.list               ``{realms: [{id, name, archived,             ``workspace_lists.read_realm_list``
(``limit?``)                     default_workspace_id, slug, server_id,
                                 workspaces, sync, actions}], active_realm_id,
                                 default_realm_id}`` — every realm, archived
                                 too (a handful), most recently updated first
runtime.realm.get (``realm_id``) ``{realm}`` — the frame's realm row          ``workspace_lists.read_realm``
runtime.board.list               ``{boards: [{board_id, workspace_id, title,  ``board_store.summary.read_board_list``
(``workspace_id?``)              revision, updated_at, orphaned}],
                                 boards_unreadable}`` — the workspace's
                                 boards; unscoped, the 5 newest
runtime.board.get                ``{board}`` — the frame's board row          ``board_store.summary.read_board``
(``board_id``)                   (columns, masked card rows, flags)
runtime.persona.chat.list        ``{chats: [{session_id, persona_instance_id, ``persona_chat_history.chat_list.
(``persona_instance_id?``,       title, state, updated_at, runtime_state,     read_persona_chat_list``
``client_scope?``)               clarify_token, holder_retired}]}`` newest
                                 first — the agent's chats (``runtime_state``
                                 ``busy`` while a turn runs);
                                 unscoped, the 5 newest; one chat's turns
                                 are ``runtime.persona.chat.history``; an
                                 account's: its own and untagged chats only
runtime.persona.chat.trace       ``{trace: {persona_instance_id, persona_id,  ``persona_chat_history.trace.
(``persona_instance_id``,        session_id, entries}}`` — the frame's        read_persona_chat_trace``
``client_scope?``)               ``persona_chat_trace`` row for that agent's
                                 chat (its recent turns' tool and progress
                                 entries); none yet: ``entries: []``;
                                 another account's chat: 4090
                                 ``conversation_owner_changed``
runtime.operator.channel.list    ``{channels: [{channel_id,                   ``operator_channels.listing.
                                 persona_instance_id, persona_id, session_id, read_operator_channel_list``
                                 display_name, state, conversation_status}]}``
                                 — one per agent (an account's: the
                                 agents it may read, and ``complete``)
runtime.operator.channel.get     ``{channel}`` — the frame's channel row      ``operator_channels.listing.
(``channel_id``)                                                              read_operator_channel``
runtime.persona.instance.resolve ``{canonical: {id: canonical_id}}`` — each   ``persona_assignments.
(``persona_instance_ids``)       asked id looked up in the frame's            identity_lookup.
                                 ``identity_map`` (itself when no alias)      resolve_persona_instance_ids``
runtime.skills.installed.list    ``{skills: [{name, category, description,    ``prompt_observability.installed_skills.
                                 source_kind, loadable}]}`` by name — every   read_installed_skill_list``
                                 installed skill (install-wide, no recency:
                                 unscoped, the catalog's cap)
runtime.skills.installed.get     ``{skill}`` — the installed catalog's row an ``prompt_observability.installed_skills.
(``skill``)                      agent's ``available_skills`` carries for it  read_installed_skill``
                                 (no agent asked: ``status`` ``available``)
================================ ============================================ ==========================================

``runtime.persona.instance.steering`` (``workspace_id``) answers ``{workspace_id, complete, reason?, steering:
[{persona_instance_id, parents: [{persona_instance_id, flow_graph_id}], steers}]}`` from
``persona_assignments.roster.read_persona_instance_steering``: the workspace's agents, each one's
``steered_by`` in fan-in order, the saved flow chart that set each
edge (null: none) and the agents it steers in that workspace.

``runtime.operator.channel.deliveries.subscribe`` (``watch?``) answers ``{subscribed}``, then pushes
``runtime.operator.channel.deliveries.changed {session_id, persona_instance_id, dispatch_id}`` each time a
delivery turn is forged into a chat (``dispatch_delivery.forge``): re-read ``runtime.operator.channel.get``.

``runtime.lists.subscribe`` (``watch?``) answers ``{subscribed}``, then pushes ``runtime.lists.changed {kind, ...}``
when a list moves: ``workspaces {workspace_id, realm_id?, change}``, ``realms {realm_id, change}``, ``agents
{persona_instance_id, workspace_ids}``, ``chats {persona_instance_id, session_id}`` (``serve.list_changes``).

``runtime.prompt_observability.revision`` (``instance_id``) answers ``{revision: {persona_instance_id,
session_id, context_id, system_prompt_hash, revision}}`` (``prompt_observability.revision``): a token that
moves when the agent's chat finishes a turn or its stored system prompt changes.

**Whose facts** (owner ruling 2026-12-18, revision 23). Every call here that names or lists a workspace, realm,
board, channel or agent answers only what THE workspace access rule (``workspaces.AccessCheck``) lets the asking
reader read (``account_fence``, which declares every read-tier method): one it may not read is answered as a
missing one, a membership the backend could not answer is ``membership_unavailable``, and a list built for an
account filters before its cut and says ``complete`` (false when a membership was unknown). A paired device is
the account its pairing bound, named or not. The operator's answers are unchanged, except that a missing
``workspace_id`` is ``not_found`` for it too. An operator channel read by an account carries only the chats the
chats' one owner rule opens to it (revision 24, ``operator_channels.listing``).

``limit`` (1-200) cuts a list to its first rows. An unknown ``board_id`` / ``channel_id`` / ``persona_instance_id`` (the trace) / ``persona_id`` / ``workspace_id`` / ``realm_id`` / ``skill`` / ``instance_id`` (the prompt revision) is
``not_found`` (4001). The honoured params
are :data:`READ_METHOD_PARAMS`, published in the manifest's ``params`` block; any other
key, or a value of the wrong type, is ``invalid_params``.

Tier ``read``; the unscoped lists take no params (any is refused ``invalid_params``). All answer on
the read lane; read-only (``runtime.persona.list`` admits new local profiles first, as a frame
build does). A failed read is ``handler_failed`` with ``error_class`` only. This module
imports nothing under ``agent_runtime.snapshot`` (plan
``docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md`` §4).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.account_fence import refusal
from agent_runtime.serve.rpc.serve_rpc.registry import publish_params

__layer__ = "lanes"

__all__ = [
    "ID_LIMIT",
    "READ_METHOD_PARAMS",
    "Refused",
    "bad_limit",
    "bad_param",
    "client_scope_param",
    "detail_read",
    "fence",
    "id_param",
    "list_read",
    "one_item",
    "params_refused",
    "row_limit_param",
    "scoped_list_read",
]


def list_read(rid: Any, params: dict, context: RpcContext | None, method_name: str, read: Callable[[], dict]) -> dict:
    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_params"})

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

        try:
            with runtime_resolution_scope():
                result = read()
        except Refused as refused:
            return refused.frame
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(
                rid,
                ERR_HANDLER_FAILED,
                f"{method_name} failed",
                {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__},
            )
        return ok(rid, to_jsonable(result))

    return defer_read(rid, method_name, context, answer)


#: The honoured ``params`` of the lean list and detail calls, published in the manifest's ``params`` block.
READ_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.persona.instance.list": ("workspace_id", "realm_id", "client_scope"),
    "runtime.workspace.list": ("realm_id", "limit", "client_scope"),
    "runtime.realm.list": ("limit", "client_scope"),
    "runtime.persona.instance.steering": ("workspace_id", "client_scope"),
    "runtime.persona.instance.subscribe": ("workspace_id", "client_scope"),
    "runtime.persona.list": ("client_scope",),
    "runtime.persona.get": ("persona_id", "client_scope"),
    "runtime.workspace.get": ("workspace_id", "client_scope"),
    "runtime.realm.get": ("install_id", "realm_id", "client_scope"),
    "runtime.realm.agent_rekeys.resolve": ("realm_id", "persona_instance_ids", "client_scope"),
    "runtime.board.list": ("workspace_id", "client_scope"),
    "runtime.board.get": ("board_id", "client_scope"),
    "runtime.persona.chat.list": ("persona_instance_id", "client_scope"),
    "runtime.persona.chat.get": ("session_id", "client_scope"),
    "runtime.persona.chat.trace": ("persona_instance_id", "client_scope"),
    "runtime.operator.channel.list": ("client_scope",),
    "runtime.operator.channel.get": ("channel_id", "client_scope"),
    "runtime.operator.channel.deliveries.subscribe": ("watch", "client_scope"),
    "runtime.lists.subscribe": ("watch", "client_scope"),
    "runtime.prompt_observability.revision": ("instance_id", "client_scope"),
    "runtime.persona.instance.resolve": ("persona_instance_ids", "install_id", "client_scope", "targets"),
    "runtime.skills.installed.get": ("skill",),
}
publish_params(READ_METHOD_PARAMS)

ID_LIMIT = 200
#: The most rows a ``limit`` may ask a list for.
_ROW_LIMIT = 200


def row_limit_param(params: dict) -> tuple[bool, int | None]:
    """``(ok, value)``: ``limit`` absent, or a whole number from 1 to 200 (never a bool)."""

    value = params.get("limit")
    if value is None:
        return (True, None)
    if type(value) is not int or not 1 <= value <= _ROW_LIMIT:
        return (False, None)
    return (True, value)


def bad_limit(rid: Any) -> dict:
    return err(rid, ERR_INVALID_PARAMS, f"limit must be a whole number from 1 to {_ROW_LIMIT}.",
               {"reason": "invalid_params", "param": "limit"})


def scoped_list_read(rid: Any, context: RpcContext | None, method_name: str, key: str, value: str,
                      read: Callable[[], dict | None]) -> dict:
    """A list scoped by an id that must exist: the list's answer, or ``not_found`` when *read* finds no scope."""

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

        try:
            with runtime_resolution_scope():
                result = read()
        except Refused as refused:
            return refused.frame
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(rid, ERR_HANDLER_FAILED, f"{method_name} failed",
                       {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__})
        if result is None:
            return _not_found(rid, key, value)
        return ok(rid, to_jsonable(result))

    return defer_read(rid, method_name, context, answer)


def id_param(params: dict, key: str, *, required: bool) -> tuple[bool, str | None]:
    """``(ok, value)``: *key* absent (when optional) or a non-blank id string of at most 200 characters."""

    value = params.get(key)
    if value is None:
        return (not required, None)
    # MUTATION: drop the type arm and test_a_lean_call_refuses_a_bad_param reddens.
    if not isinstance(value, str) or not value.strip() or len(value) > ID_LIMIT:
        return (False, None)
    return (True, value)


def client_scope_param(params: dict) -> tuple[bool, str | None]:
    """``(ok, value)``: the account the caller acts as (the dispatcher's checked one for a paired
    device), absent, or a well-formed scope (``conversation_owner.request_client_scope``)."""

    from agent_runtime.chats import ConversationOwnerError, request_client_scope

    try:
        return (True, request_client_scope(params))
    except ConversationOwnerError:
        return (False, None)


class Refused(Exception):
    """A read's own refusal frame, answered as is by :func:`list_read`, :func:`scoped_list_read` and
    :func:`detail_read`."""

    def __init__(self, frame: dict):
        super().__init__(frame["error"]["data"]["reason"])
        self.frame = frame


def params_refused(rid: Any, method_name: str, params: dict) -> dict | None:
    if set(params) - set(READ_METHOD_PARAMS[method_name]):
        return err(rid, ERR_INVALID_PARAMS, f"{method_name} takes only {', '.join(READ_METHOD_PARAMS[method_name])}.",
                   {"reason": "invalid_params"})
    return None


def bad_param(rid: Any, key: str) -> dict:
    return err(rid, ERR_INVALID_PARAMS, f"{key} must be a non-empty id string.", {"reason": "invalid_params", "param": key})


def _not_found(rid: Any, key: str, value: str) -> dict:
    return err(rid, ERR_NOT_FOUND, f"No such {key.removesuffix('_id')}.", {"reason": "not_found", key: value})


def one_item(rid: Any, params: dict, context: RpcContext | None, method_name: str, field: str, key: str,
              read: Callable[[str], dict | None]) -> dict:
    """A detail verb over one required id param: refuses a foreign key or a bad id, then :func:`detail_read`."""

    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, value = id_param(params, key, required=True)
    if not good:
        return bad_param(rid, key)
    return detail_read(rid, context, method_name, field, key, value, lambda: read(value))


def detail_read(rid: Any, context: RpcContext | None, method_name: str, field: str, key: str, value: str,
                 read: Callable[[], dict | None]) -> dict:
    """:func:`list_read` for one item: ``{field: row}``, or ``not_found`` (4001) when *read* finds none."""

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

        try:
            with runtime_resolution_scope():
                row = read()
        except Refused as refused:
            return refused.frame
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


def fence(rid: Any, answer, key: str, value: Any, *, readable_missing: bool = False) -> None:
    """Raise the read's refusal unless the rule allows it (``account_fence.refusal``). ``readable_missing``: a
    missing agent is left to the read's own missing answer (the operator's ``not_found`` is unchanged)."""

    from agent_runtime.workspaces import Access

    if readable_missing and answer is Access.MISSING:
        return
    frame = refusal(rid, answer, key, value)
    if frame is not None:
        raise Refused(frame)
