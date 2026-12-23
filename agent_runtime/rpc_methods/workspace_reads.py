"""The reads about a workspace, a realm and a workspace's steering.

Each answers only what THE workspace access rule lets the asking reader read (``account_fence``; row
``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE``): a workspace or realm
it may not read is answered as a missing one, and a membership that could not be checked is
``membership_unavailable`` (a list: ``complete: false``).
``read_frames.py``'s module doc and :data:`READ_METHOD_PARAMS` describe and publish them.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ, NotFound
from agent_runtime.serve_methods import RpcContext, defer_read, ok, refused_frame
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import access_check, refusal
from agent_runtime.rpc_methods.read_frames import (
    bad_limit, bad_param, fence, id_param, list_read, one_item, params_refused,
    row_limit_param, scoped_list_read,
)

__layer__ = "lanes"

__all__ = [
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
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = id_param(params, "workspace_id", required=True)
    if not good:
        return bad_param(rid, "workspace_id")

    def read() -> dict:
        from agent_runtime.agent_views import read_persona_instance_steering

        check = access_check(params, context)
        # MUTATION: skip this fence and test_read_accounts' stranger reads another account's steering.
        fence(rid, check.workspace(workspace_id), "workspace_id", workspace_id)
        return {"workspace_id": workspace_id, **read_persona_instance_steering(workspace_id, check=check)}

    return list_read(rid, {}, context, method_name, read)


@method("runtime.workspace.list", tier=TIER_READ)
def _runtime_workspace_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Workspace inventory with scope, completeness, active id and actions. Only an explicit limit cuts it."""

    method_name = "runtime.workspace.list"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, realm_id = id_param(params, "realm_id", required=False)
    if not good:
        return bad_param(rid, "realm_id")
    good, limit = row_limit_param(params)
    if not good:
        return bad_limit(rid)

    def read() -> dict | None:
        from agent_runtime.workspace_admin import read_workspace_list

        check = access_check(params, context)
        if realm_id is not None:
            fence(rid, check.realm(realm_id), "realm_id", realm_id)
        readable = None if check.reader.unbounded else check.readable()
        return read_workspace_list(realm_id=realm_id, limit=limit, readable=readable)

    if realm_id is None:
        return list_read(rid, {}, context, method_name, read)  # type: ignore[arg-type]
    return scoped_list_read(rid, context, method_name, "realm_id", realm_id, read)


@method("runtime.workspace.get", tier=TIER_READ)
def _runtime_workspace_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One workspace's detail and actions."""

    def read(workspace_id: str) -> dict | None:
        from agent_runtime.workspace_admin import read_workspace

        fence(rid, access_check(params, context).workspace(workspace_id), "workspace_id", workspace_id)
        return read_workspace(workspace_id)

    return one_item(rid, params, context, "runtime.workspace.get", "workspace", "workspace_id", read)


@method("runtime.realm.list", tier=TIER_READ)
def _runtime_realm_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every realm (archived too) as a lean row, most recently updated first (``limit`` cuts it), the
    active one's id and the default one's."""

    method_name = "runtime.realm.list"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, limit = row_limit_param(params)
    if not good:
        return bad_limit(rid)

    def read() -> dict:
        from agent_runtime.workspace_admin import read_realm_list

        return read_realm_list(limit=limit, check=access_check(params, context))

    return list_read(rid, {}, context, method_name, read)


@method("runtime.realm.get", tier=TIER_READ)
def _runtime_realm_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One realm's detail and actions."""

    from agent_runtime.rpc_methods.realm import _request, operator_realm_row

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
        data = read()
        realm_id = asked["realm_id"]
        return refusal(rid, access_check(params, context).realm(realm_id), "realm_id", realm_id,
                       missing=lambda: refused_frame(rid, method_name, NotFound("realm"))) or ok(rid, data)

    return defer_read(rid, method_name, context, answer)
