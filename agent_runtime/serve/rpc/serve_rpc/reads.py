"""The lean, scoped list calls Eternia reads each screen's facts with, and their detail verbs.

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
                                 last); unscoped, every workspace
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
                                 — one per agent, so unscoped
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

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "READ_METHOD_PARAMS",
    "_runtime_board_get",
    "_runtime_board_list",
    "_runtime_lists_subscribe",
    "_runtime_operator_channel_deliveries_subscribe",
    "_runtime_operator_channel_get",
    "_runtime_operator_channel_list",
    "_runtime_persona_chat_list",
    "_runtime_persona_chat_trace",
    "_runtime_persona_get",
    "_runtime_persona_instance_list",
    "_runtime_persona_instance_resolve",
    "_runtime_persona_instance_steering",
    "_runtime_persona_instance_subscribe",
    "_runtime_persona_list",
    "_runtime_prompt_observability_revision",
    "_runtime_realm_get",
    "_runtime_realm_list",
    "_runtime_skills_installed_get",
    "_runtime_skills_installed_list",
    "_runtime_workspace_get",
    "_runtime_workspace_list",
]


def _list_read(rid: Any, params: dict, context: RpcContext | None, method_name: str, read: Callable[[], dict]) -> dict:
    if params:
        return err(rid, ERR_INVALID_PARAMS, "No parameters expected.", {"reason": "invalid_params"})

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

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
    """A workspace's agents as lean rows (unscoped: the 5 most recently updated)."""

    method_name = "runtime.persona.instance.list"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = _id_param(params, "workspace_id", required=False)
    if not good:
        return _bad_param(rid, "workspace_id")
    good, realm_id = _id_param(params, "realm_id", required=False)
    if not good or (realm_id is not None and workspace_id is not None):
        return err(rid, ERR_INVALID_PARAMS, f"{method_name} takes one scope: workspace_id or realm_id.",
                   {"reason": "invalid_params", "param": "realm_id"})
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")

    def read() -> dict | None:
        from agent_runtime.agents import enrich_agent_read, read_persona_instance_list
        from agent_runtime.workspaces import realm_exists

        # MUTATION: skip this check and test_an_unknown_realm_scope_is_not_found reddens (an empty list).
        if realm_id is not None and not realm_exists(realm_id):
            return None
        rows = read_persona_instance_list(workspace_id=workspace_id, realm_id=realm_id, client_scope=asker)
        return enrich_agent_read({"persona_instances": rows}, caller=getattr(context, "caller", None),
                                 client_scope=asker, workspace_id=workspace_id, realm_id=realm_id)

    if realm_id is None:
        return _list_read(rid, {}, context, method_name, read)  # type: ignore[arg-type]
    return _scoped_list_read(rid, context, method_name, "realm_id", realm_id, read)


@method("runtime.persona.instance.subscribe", tier=TIER_READ)
def _runtime_persona_instance_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Watch one workspace's agents: its list now, then ``runtime.persona.instance.changed`` per move.

    The answer is ``runtime.persona.instance.list``'s for the workspace plus ``subscribed``; each later
    notification is ``{workspace_id, persona_instance_id, state, working}`` (``agent_runtime/serve/socket/instance_push.py``),
    sent when an agent's turn starts or ends or a write moves its state. A caller with no push channel
    is refused (``no_push_channel``): the list call is its read."""

    method_name = "runtime.persona.instance.subscribe"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = _id_param(params, "workspace_id", required=True)
    if not good:
        return _bad_param(rid, "workspace_id")
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")
    from agent_runtime.serve.socket.instance_push import publish_instance_change  # noqa: F401 — loading the serve registers the push
    from agent_runtime.serve.socket.serve_workspace_subscriptions import PERSONA_INSTANCE_SUBSCRIPTIONS

    if context is None or not PERSONA_INSTANCE_SUBSCRIPTIONS.register(context.connection_key, context.emit,
                                                                      workspace_id):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "runtime.persona.instance.list instead.", {"reason": "no_push_channel"})

    def read() -> dict:
        from agent_runtime.agents import enrich_agent_read, read_persona_instance_list

        rows = read_persona_instance_list(workspace_id=workspace_id, client_scope=asker)
        return enrich_agent_read({"subscribed": True, "workspace_id": workspace_id, "persona_instances": rows},
                                 caller=context.caller, client_scope=asker, workspace_id=workspace_id)

    return _list_read(rid, {}, context, method_name, read)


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


@method("runtime.persona.list", tier=TIER_READ)
def _runtime_persona_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Lean agent templates with readiness, gateway status and placements. New local
    profiles are admitted as personas first, at most once per discovery window, as a frame
    build does, so the list names a profile made since the last frame."""

    def read() -> dict:
        from agent_runtime.agents import enrich_agent_read, read_persona_list_with_new_profiles
        from agent_runtime.prompt_observability import _SkillObservabilityResolver

        rows = read_persona_list_with_new_profiles(skill_resolver=_SkillObservabilityResolver(root_registries=None))
        return enrich_agent_read(rows, caller=getattr(context, "caller", None), client_scope=asker)

    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")
    return _list_read(rid, {k: v for k, v in params.items() if k != "client_scope"}, context, "runtime.persona.list", read)


@method("runtime.persona.get", tier=TIER_READ)
def _runtime_persona_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One template's detail: the frame's row for it (missing skills and MCP servers included)."""

    def read(persona_id: str) -> dict | None:
        from agent_runtime.agents import enrich_agent_read, read_persona_template
        from agent_runtime.prompt_observability import _SkillObservabilityResolver

        row = read_persona_template(persona_id, skill_resolver=_SkillObservabilityResolver(root_registries=None))
        if row is None:
            return None
        return enrich_agent_read({"persona": row}, caller=getattr(context, "caller", None), client_scope=asker)["persona"]

    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")

    return _one_item(rid, params, context, "runtime.persona.get", "persona", "persona_id", read)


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


#: The honoured ``params`` of the lean list and detail calls, published in the manifest's ``params`` block.
READ_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.persona.instance.list": ("workspace_id", "realm_id", "client_scope"),
    "runtime.workspace.list": ("realm_id", "limit"),
    "runtime.realm.list": ("limit",),
    "runtime.persona.instance.steering": ("workspace_id",),
    "runtime.persona.instance.subscribe": ("workspace_id", "client_scope"),
    "runtime.persona.list": ("client_scope",),
    "runtime.persona.get": ("persona_id", "client_scope"),
    "runtime.workspace.get": ("workspace_id",),
    "runtime.realm.get": ("install_id", "realm_id"),
    "runtime.realm.agent_rekeys.resolve": ("realm_id", "persona_instance_ids", "client_scope"),
    "runtime.board.list": ("workspace_id",),
    "runtime.board.get": ("board_id",),
    "runtime.persona.chat.list": ("persona_instance_id", "client_scope"),
    "runtime.persona.chat.get": ("session_id", "client_scope"),
    "runtime.persona.chat.trace": ("persona_instance_id", "client_scope"),
    "runtime.operator.channel.get": ("channel_id",),
    "runtime.operator.channel.deliveries.subscribe": ("watch",),
    "runtime.lists.subscribe": ("watch", "client_scope"),
    "runtime.prompt_observability.revision": ("instance_id", "client_scope"),
    "runtime.persona.instance.resolve": ("persona_instance_ids", "install_id", "client_scope", "targets"),
    "runtime.skills.installed.get": ("skill",),
}

_ID_LIMIT = 200
#: The most rows a ``limit`` may ask a list for.
_ROW_LIMIT = 200


def _row_limit_param(params: dict) -> tuple[bool, int | None]:
    """``(ok, value)``: ``limit`` absent, or a whole number from 1 to 200 (never a bool)."""

    value = params.get("limit")
    if value is None:
        return (True, None)
    if type(value) is not int or not 1 <= value <= _ROW_LIMIT:
        return (False, None)
    return (True, value)


def _bad_limit(rid: Any) -> dict:
    return err(rid, ERR_INVALID_PARAMS, f"limit must be a whole number from 1 to {_ROW_LIMIT}.",
               {"reason": "invalid_params", "param": "limit"})


def _scoped_list_read(rid: Any, context: RpcContext | None, method_name: str, key: str, value: str,
                      read: Callable[[], dict | None]) -> dict:
    """A list scoped by an id that must exist: the list's answer, or ``not_found`` when *read* finds no scope."""

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

        try:
            with runtime_resolution_scope():
                result = read()
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(rid, ERR_HANDLER_FAILED, f"{method_name} failed",
                       {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__})
        if result is None:
            return _not_found(rid, key, value)
        return ok(rid, to_jsonable(result))

    return defer_read(rid, method_name, context, answer)


def _id_param(params: dict, key: str, *, required: bool) -> tuple[bool, str | None]:
    """``(ok, value)``: *key* absent (when optional) or a non-blank id string of at most 200 characters."""

    value = params.get(key)
    if value is None:
        return (not required, None)
    # MUTATION: drop the type arm and test_a_lean_call_refuses_a_bad_param reddens.
    if not isinstance(value, str) or not value.strip() or len(value) > _ID_LIMIT:
        return (False, None)
    return (True, value)


def _client_scope_param(params: dict) -> tuple[bool, str | None]:
    """``(ok, value)``: the account the caller acts as (the dispatcher's checked one for a paired
    device), absent, or a well-formed scope (``conversation_owner.request_client_scope``)."""

    from agent_runtime.chats import ConversationOwnerError, request_client_scope

    try:
        return (True, request_client_scope(params))
    except ConversationOwnerError:
        return (False, None)


class _Refused(Exception):
    """A read's own refusal frame, answered as is by :func:`_detail_read`."""

    def __init__(self, frame: dict):
        super().__init__(frame["error"]["data"]["reason"])
        self.frame = frame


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
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")

    def read() -> dict:
        from agent_runtime.chats import read_persona_chat_list

        return {"chats": read_persona_chat_list(persona_instance_id=instance_id, client_scope=asker)}

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.persona.chat.get", tier=TIER_READ)
def _runtime_persona_chat_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One chat by its id alone: ``{chat}``, its list row plus ``persona_id`` and ``workspace_id``;
    ``session_not_found`` when no chat has that id or the asking account may not open it."""

    method_name = "runtime.persona.chat.get"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, session_id = _id_param(params, "session_id", required=True)
    if not good:
        return _bad_param(rid, "session_id")
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")

    def read() -> dict:
        from agent_runtime.chats import read_persona_chat

        chat = read_persona_chat(session_id, client_scope=asker)
        if chat is None:
            raise _Refused(err(rid, ERR_NOT_FOUND, "No such chat.",
                               {"reason": "session_not_found", "session_id": session_id}))
        return chat

    return _detail_read(rid, context, method_name, "chat", "session_id", session_id, read)


@method("runtime.persona.chat.trace", tier=TIER_READ)
def _runtime_persona_chat_trace(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One agent's chat trace: the frame's ``persona_chat_trace`` row for it (tool and progress entries)."""

    method_name = "runtime.persona.chat.trace"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, instance_id = _id_param(params, "persona_instance_id", required=True)
    if not good:
        return _bad_param(rid, "persona_instance_id")
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")

    def read() -> dict | None:
        from agent_runtime.chats import read_owned_persona_chat_trace

        trace, refused = read_owned_persona_chat_trace(instance_id, asker)
        if refused is not None:
            reason = str(refused["error_kind"])
            raise _Refused(err(rid, ERR_CONFLICT if reason == "conversation_owner_changed" else ERR_HANDLER_FAILED,
                               refused["error"], {"reason": reason}))
        return trace

    return _detail_read(rid, context, method_name, "trace", "persona_instance_id", instance_id, read)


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


@method("runtime.lists.subscribe", tier=TIER_READ)
def _runtime_lists_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Watch every list Eternia reads by call: ``{subscribed}``, then ``runtime.lists.changed {kind, ...}``
    each time one moves (``serve.list_changes`` names the kinds and their ids); re-read only that list.
    ``watch: false`` stops it; a caller with no push channel is refused (``no_push_channel``). The
    connection hears only of the chats its account (``client_scope``, a paired device's bound one) may read."""

    from agent_runtime.serve.socket import list_changes
    from agent_runtime.serve.socket.serve_workspace_subscriptions import LIST_SUBSCRIPTIONS, LIST_WATCH_KEY, watch_as_account

    method_name = "runtime.lists.subscribe"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    watching = params.get("watch", True)
    if type(watching) is not bool:
        return _bad_param(rid, "watch")
    key = context.connection_key if context is not None else None
    if not watching:
        LIST_SUBSCRIPTIONS.unwatch(key, LIST_WATCH_KEY)
        return ok(rid, {"subscribed": False})
    good, asker = _client_scope_param(params)
    if not good:
        return _bad_param(rid, "client_scope")
    from agent_runtime.serve.rpc.serve_rpc.instance_history import chat_reader_current, mission_reader_current

    audience = {
        list_changes.ListKind.CHATS: chat_reader_current,
        list_changes.ListKind.MISSIONS: mission_reader_current,
    }

    def emit(frame):
        kind = frame["params"].get("kind")
        check = audience.get(kind)
        if check and not check(context.caller, asker):
            return
        if kind == list_changes.ListKind.FLOW:
            from agent_runtime.serve.rpc.serve_rpc.console_operations import flow_notice

            frame = flow_notice(frame["params"], params, context)
            if frame is None:
                return
        context.emit(frame)

    if context is None or context.emit is None or not watch_as_account(LIST_SUBSCRIPTIONS, key, emit, LIST_WATCH_KEY, asker):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "the lists by call instead.", {"reason": "no_push_channel"})
    list_changes.follow_chat_moves()
    return ok(rid, {"subscribed": True})


@method("runtime.prompt_observability.revision", tier=TIER_READ)
def _runtime_prompt_observability_revision(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One agent's prompt revision: ``{revision: {persona_instance_id, session_id, context_id, system_prompt_hash,
    revision}}``; re-read ``runtime.prompt_observability.agent`` when ``revision`` moves."""

    def read(instance_id: str) -> dict | None:
        from agent_runtime.prompt_observability import read_prompt_revision

        from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader

        return read_prompt_revision(instance_id, reader=artifact_reader(params, context))

    return _one_item(rid, params, context, "runtime.prompt_observability.revision", "revision", "instance_id", read)


@method("runtime.persona.instance.resolve", tier=TIER_READ)
def _runtime_persona_instance_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Resolve aliases or prove exact scoped instance, placement and child targets."""

    from agent_runtime.agents import MAX_RESOLVE_IDS

    method_name = "runtime.persona.instance.resolve"
    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    valid, _ = _client_scope_param(params)
    if not valid:
        return _bad_param(rid, "client_scope")
    if "targets" in params or "install_id" in params:
        def exact() -> dict:
            from agent_runtime.agents import resolve_agent_targets
            from agent_runtime.install_roots import runtime_resolution_scope
            from agent_runtime.vocabulary import to_jsonable

            try:
                with runtime_resolution_scope():
                    result = resolve_agent_targets(params, caller=context.caller if context else None)
            except ValueError:
                return _bad_param(rid, "targets")
            return ok(rid, to_jsonable(result))

        return defer_read(rid, method_name, context, exact)
    ids = params.get("persona_instance_ids")
    if (not isinstance(ids, list) or not ids or len(ids) > MAX_RESOLVE_IDS
            or not all(isinstance(item, str) and item.strip() and len(item) <= _ID_LIMIT for item in ids)):
        return err(rid, ERR_INVALID_PARAMS, f"persona_instance_ids must be 1-{MAX_RESOLVE_IDS} id strings.",
                   {"reason": "invalid_params", "param": "persona_instance_ids"})

    def read() -> dict:
        from agent_runtime.agents import resolve_persona_instance_ids

        return {"canonical": resolve_persona_instance_ids(ids)}

    return _list_read(rid, {}, context, method_name, read)


@method("runtime.skills.installed.list", tier=TIER_READ, takes_client_scope=False)
def _runtime_skills_installed_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every installed skill as a lean row, by name (install-wide, so unscoped)."""

    def read() -> dict:
        from agent_runtime.prompt_observability.installed_skills import read_installed_skill_list

        return {"skills": read_installed_skill_list()}

    return _list_read(rid, params, context, "runtime.skills.installed.list", read)


@method("runtime.skills.installed.get", tier=TIER_READ)
def _runtime_skills_installed_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One installed skill's detail: the catalog row an agent's ``available_skills`` carries for it."""

    def read(skill: str) -> dict | None:
        from agent_runtime.prompt_observability.installed_skills import read_installed_skill

        return read_installed_skill(skill)

    return _one_item(rid, params, context, "runtime.skills.installed.get", "skill", "skill", read)


def _one_item(rid: Any, params: dict, context: RpcContext | None, method_name: str, field: str, key: str,
              read: Callable[[str], dict | None]) -> dict:
    """A detail verb over one required id param: refuses a foreign key or a bad id, then :func:`_detail_read`."""

    refused = _params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, value = _id_param(params, key, required=True)
    if not good:
        return _bad_param(rid, key)
    return _detail_read(rid, context, method_name, field, key, value, lambda: read(value))


def _detail_read(rid: Any, context: RpcContext | None, method_name: str, field: str, key: str, value: str,
                 read: Callable[[], dict | None]) -> dict:
    """:func:`_list_read` for one item: ``{field: row}``, or ``not_found`` (4001) when *read* finds none."""

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_resolution_scope
        from agent_runtime.vocabulary import to_jsonable

        try:
            with runtime_resolution_scope():
                row = read()
        except _Refused as refused:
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
