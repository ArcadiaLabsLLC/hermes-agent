"""The agent reads: a workspace's agents as lean rows and their watch, agent templates, and alias resolution."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, RpcContext, defer_read, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import (
    InstancePlaces, access_check, push_watch, readable_placements, refusal,
)
from agent_runtime.rpc_methods.read_frames import (
    ID_LIMIT, Refused, bad_param, client_scope_param, fence, id_param, list_read, one_item, params_refused,
    scoped_list_read,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_persona_get",
    "_runtime_persona_instance_list",
    "_runtime_persona_instance_resolve",
    "_runtime_persona_instance_subscribe",
    "_runtime_persona_list",
]


@method("runtime.persona.instance.list", tier=TIER_READ)
def _runtime_persona_instance_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """A workspace's agents as lean rows (unscoped: the 5 most recently updated)."""

    method_name = "runtime.persona.instance.list"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = id_param(params, "workspace_id", required=False)
    if not good:
        return bad_param(rid, "workspace_id")
    good, realm_id = id_param(params, "realm_id", required=False)
    if not good or (realm_id is not None and workspace_id is not None):
        return err(rid, ERR_INVALID_PARAMS, f"{method_name} takes one scope: workspace_id or realm_id.",
                   {"reason": "invalid_params", "param": "realm_id"})
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")

    def read() -> dict | None:
        from agent_runtime.agent_views import read_persona_instance_list
        from agent_runtime.agent_actions import action_inventory, project_agent_read
        from agent_runtime.workspace_admin import realm_exists

        # MUTATION: skip this check and test_an_unknown_realm_scope_is_not_found reddens (an empty list).
        if realm_id is not None and not realm_exists(realm_id):
            return None
        check = access_check(params, context)
        if realm_id is not None:
            fence(rid, check.realm(realm_id), "realm_id", realm_id)
        elif workspace_id is not None:
            fence(rid, check.workspace(workspace_id), "workspace_id", workspace_id)
        index = action_inventory(getattr(context, "authority", None), asker)
        rows = read_persona_instance_list(workspace_id=workspace_id, realm_id=realm_id, client_scope=asker,
                                          admits=None if check.reader.unbounded else check.readable().admits,
                                          readable=index.readable if index else None)
        return project_agent_read({"persona_instances": rows}, index, asker, workspace_id, realm_id)

    if realm_id is None:
        return list_read(rid, {}, context, method_name, read)  # type: ignore[arg-type]
    return scoped_list_read(rid, context, method_name, "realm_id", realm_id, read)


@method("runtime.persona.instance.subscribe", tier=TIER_READ)
def _runtime_persona_instance_subscribe(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Watch one workspace's agents: its list now, then ``runtime.persona.instance.changed`` per move.

    The answer is ``runtime.persona.instance.list``'s for the workspace plus ``subscribed``; each later
    notification is ``{workspace_id, persona_instance_id, state, working}`` (``agent_runtime/serve/socket/instance_push.py``),
    sent when an agent's turn starts or ends or a write moves its state. A caller with no push channel
    is refused (``no_push_channel``): the list call is its read."""

    method_name = "runtime.persona.instance.subscribe"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    good, workspace_id = id_param(params, "workspace_id", required=True)
    if not good:
        return bad_param(rid, "workspace_id")
    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")
    from agent_runtime.serve import PERSONA_INSTANCE_SUBSCRIPTIONS, hear_instance_changes, list_changes

    if context is None or not PERSONA_INSTANCE_SUBSCRIPTIONS.register(
            context.connection_key, context.emit, workspace_id, push_watch(params, context, workspace_id)):
        return err(rid, ERR_HANDLER_FAILED, f"{method_name} needs a connection that can be pushed to; read "
                   "runtime.persona.instance.list instead.", {"reason": "no_push_channel"})
    # MUTATION: drop this call and test_a_subscriber_hears_each_turn_start_and_end_once hears nothing.
    hear_instance_changes()
    list_changes.follow_list_moves()

    def read() -> dict:
        from agent_runtime.agent_views import read_persona_instance_list
        from agent_runtime.agent_actions import action_inventory, project_agent_read

        frame = refusal(rid, access_check(params, context).workspace(workspace_id), "workspace_id", workspace_id)
        if frame is not None:
            # MUTATION: keep the watch here and test_read_accounts' stranger hears another account's agents move.
            PERSONA_INSTANCE_SUBSCRIPTIONS.unwatch(context.connection_key, workspace_id)
            raise Refused(frame)
        index = action_inventory(context.authority, asker)
        rows = read_persona_instance_list(workspace_id=workspace_id, client_scope=asker,
                                          readable=index.readable if index else None)
        return project_agent_read({"subscribed": True, "workspace_id": workspace_id, "persona_instances": rows},
                                  index, asker, workspace_id)

    return list_read(rid, {}, context, method_name, read)


@method("runtime.persona.list", tier=TIER_READ)
def _runtime_persona_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Lean agent templates with readiness, gateway status and placements. The agents of a
    deleted profile are put away first, so the list never names one."""

    def read() -> dict:
        from agent_runtime.agent_lifecycle import put_away_agents_of_deleted_profiles
        from agent_runtime.agent_views import read_persona_list
        from agent_runtime.prompt_observability import _SkillObservabilityResolver

        # MUTATION: drop this call and test_deleting_a_profile_takes_its_agent_and_its_copies_away reddens.
        put_away_agents_of_deleted_profiles()
        return readable_placements(read_persona_list(
            skill_resolver=_SkillObservabilityResolver(root_registries=None),
            authority=getattr(context, "authority", None), client_scope=asker), access_check(params, context))

    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")
    return list_read(rid, {k: v for k, v in params.items() if k != "client_scope"}, context, "runtime.persona.list", read)


@method("runtime.persona.get", tier=TIER_READ)
def _runtime_persona_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One template's detail: the frame's row for it (missing skills and MCP servers included)."""

    def read(persona_id: str) -> dict | None:
        from agent_runtime.agent_views import read_persona_template
        from agent_runtime.prompt_observability import _SkillObservabilityResolver

        from agent_runtime.workspace_access import Access, WorkspaceAccessUnknown

        try:
            return readable_placements(read_persona_template(
                persona_id, skill_resolver=_SkillObservabilityResolver(root_registries=None),
                authority=getattr(context, "authority", None), client_scope=asker), access_check(params, context))
        except WorkspaceAccessUnknown as unknown:
            fence(rid, Access.UNKNOWN, "workspace_id", str(unknown))

    good, asker = client_scope_param(params)
    if not good:
        return bad_param(rid, "client_scope")

    return one_item(rid, params, context, "runtime.persona.get", "persona", "persona_id", read)


@method("runtime.persona.instance.resolve", tier=TIER_READ)
def _runtime_persona_instance_resolve(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Resolve aliases or prove exact scoped instance, placement and child targets."""

    from agent_runtime.agents import MAX_RESOLVE_IDS

    method_name = "runtime.persona.instance.resolve"
    refused = params_refused(rid, method_name, params)
    if refused is not None:
        return refused
    valid, _ = client_scope_param(params)
    if not valid:
        return bad_param(rid, "client_scope")
    if "targets" in params or "install_id" in params:
        def exact() -> dict:
            from agent_runtime.agent_views import resolve_agent_targets
            from agent_runtime.install_roots import runtime_resolution_scope
            from agent_runtime.vocabulary import to_jsonable

            try:
                with runtime_resolution_scope():
                    check = access_check(params, context)
                    result = resolve_agent_targets(params, authority=context.authority if context else None,
                                                   check=None if check.reader.unbounded else check)
            except ValueError:
                return bad_param(rid, "targets")
            return ok(rid, to_jsonable(result))

        return defer_read(rid, method_name, context, exact)
    ids = params.get("persona_instance_ids")
    if (not isinstance(ids, list) or not ids or len(ids) > MAX_RESOLVE_IDS
            or not all(isinstance(item, str) and item.strip() and len(item) <= ID_LIMIT for item in ids)):
        return err(rid, ERR_INVALID_PARAMS, f"persona_instance_ids must be 1-{MAX_RESOLVE_IDS} id strings.",
                   {"reason": "invalid_params", "param": "persona_instance_ids"})

    def read() -> dict:
        from agent_runtime.agent_views import offered_persona_instances
        from agent_runtime.agents import resolve_persona_instance_ids
        from agent_runtime.workspace_access import Access

        canonical = resolve_persona_instance_ids(ids, instances=offered_persona_instances())
        check = access_check(params, context)
        if check.reader.unbounded:
            return {"canonical": canonical}
        places = InstancePlaces(check)
        # An agent the reader may not read has no alias it may learn: the asked id is answered as itself. One
        # gone from the runtime (a rekeyed lead) sits in no workspace, so its alias is every reader's.
        nameable = (Access.ALLOWED, Access.MISSING)
        # MUTATION: answer every alias and test_read_accounts' stranger resolves another account's agent.
        return {"canonical": {asked: (found if places.answer(found) in nameable else asked)
                              for asked, found in canonical.items()}}

    return list_read(rid, {}, context, method_name, read)
