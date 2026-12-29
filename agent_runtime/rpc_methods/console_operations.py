"""Native twins of the Agent Console's local operations, behind existing owners."""
from functools import partial

from agent_runtime.rpc_methods.artifact_readers import artifact_reader

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ, Refusal
from agent_runtime.serve_methods import err, ok, defer_or_inline, ERR_INVALID_PARAMS, ERR_CONFLICT
from agent_runtime.rpc_methods.identity import edit_reply
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods import read_text
from agent_runtime.vocabulary import SUPPORTED_PERMISSION_MODES
from agent_runtime.rpc_methods.account_fence import changes, readable_agents
from agent_runtime.rpc_methods.read_frames import client_scope_param
__layer__ = "lanes"


def _value_error(key: str, sentence: str) -> ValueError:
    return ValueError(key)


_console_text = partial(read_text, refuse=_value_error)


def _operation(rid, params, context, name, run):
    def execute():
        try:
            result = run(params)
            if result.get("ok") is False:
                return err(rid, ERR_CONFLICT, "The operation was refused.", result)
            import json
            if len(json.dumps(result, ensure_ascii=True)) > 900 * 1024:
                return err(rid, 4130, "This information is too large to display.",
                           {"reason": "response_too_large"})
            return ok(rid, result)
        except Refusal:
            raise
        except ValueError as exc:
            return err(rid, ERR_INVALID_PARAMS, "Invalid operation parameters.",
                       {"reason": "invalid_parameters", "field": str(exc)})
        except Exception as exc:
            return err(rid, ERR_CONFLICT, "The operation could not complete.",
                       {"reason": "operation_failed", "error_class": type(exc).__name__})
    return defer_or_inline(rid, name, context, execute)


def _console_model(params, instance):
    from agent_runtime.agent_edits import write_model_settings
    return write_model_settings(params, instance=instance)


@method("runtime.persona.instance.set_model", tier=TIER_CONSOLE)
@changes("persona_instance_id")
def instance_model(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.instance.set_model", lambda p: _console_model(p, True))


@method("runtime.persona.set_model", tier=TIER_CONSOLE)
def persona_model(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.set_model", lambda p: _console_model(p, False))


@method("runtime.persona.set_context", tier=TIER_CONSOLE)
def persona_context(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.persona.set_context")


def _permission_subject(subject):
    """``(persona, refusal)`` for the conversation ``subject`` names: a profile conversation has no persona."""
    from agent_runtime import chat_tools

    if chat_tools.is_profile_subject(subject):
        from hermes_cli.profiles import profile_exists

        name = chat_tools.profile_subject_name(subject)
        return None, (None if profile_exists(name) else {"ok": False, "error": f"profile not found: {name}"})
    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import persona_by_id

    persona = persona_by_id(load_agent_runtime_config(), subject)
    return persona, (None if persona is not None else {"ok": False, "error": f"persona not found: {subject}"})


def _permission(params, preview):
    from agent_runtime import chat_tools
    from agent_runtime.chat_history import chat_owner_refusal

    for key in ("persona_id", "session_id"):
        _console_text(params, key, required=True)
    _console_text(params, "reason", required=not preview)
    _console_text(params, "expires_at")
    if params.get("mode") not in SUPPORTED_PERMISSION_MODES:
        raise ValueError("mode")
    for key in ("ttl_seconds", "turns"):
        if params.get(key) is not None and (type(params[key]) is not int or params[key] < 1):
            raise ValueError(key)
    # MUTATION: skip this and test_a_device_reaches_only_its_accounts_chats raises the rights on another account's chat.
    if (refusal := chat_owner_refusal(params["session_id"], params.get("client_scope"))) is not None:
        return refusal
    persona, refusal = _permission_subject(params["persona_id"])
    if refusal is not None:
        return refusal
    session_id, mode = params["session_id"], params.get("mode") or ""
    if preview and persona is None:
        return chat_tools.profile_permission_preview(params["persona_id"], session_id=session_id, permission_mode=mode)
    if preview:
        from agent_runtime.agent_readiness import profile_readiness_for_visibility

        return chat_tools.persona_tool_diff(persona, session_id=session_id, permission_mode=mode,
                                            explain_mcp=True, explain_envelope=True,
                                            profile_readiness=profile_readiness_for_visibility(persona))
    return chat_tools.set_chat_permission(
        params["persona_id"] if persona is None else persona.id, persona, session_id=session_id, mode=mode,
        reason=params.get("reason") or "", expires_at=params.get("expires_at"),
        ttl_seconds=params.get("ttl_seconds"), turns=params.get("turns"))


@method("runtime.persona.permission.preview", tier=TIER_CONSOLE)
def permission_preview(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.permission.preview", lambda p: _permission(p, True))


@method("runtime.persona.permission.set", tier=TIER_CONSOLE)
@changes("session_id")
def permission_set(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.permission.set", lambda p: _permission(p, False))


@method("runtime.prompt_context.show", tier=TIER_CONSOLE)
def prompt_context(rid, params, context=None):
    def read(p):
        from agent_runtime.prompt_observability import load_persisted_context_row

        _console_text(p, "context_id", required=True)
        result = load_persisted_context_row(p["context_id"])
        if (result is None or result.get("context_id") != p["context_id"]
                or not artifact_reader(p, context).admits(result.get("session_id"))):
            return {"found": False, "context_id": p["context_id"]}
        return result
    return _operation(rid, params, context, "runtime.prompt_context.show", read)


def _agent_refused(p, context):
    """``{found: false}`` for an agent the reader may not read (as for one that does not exist), or the
    ``membership_unavailable`` refusal; ``None`` when it may read it or no agent has that id (a persona id
    answers its install-wide template)."""
    from agent_runtime.rpc_methods.account_fence import InstancePlaces, access_check
    from agent_runtime.workspace_access import Access

    places = InstancePlaces(access_check(p, context))
    seat = places.seat(p["instance_id"])
    answer = Access.ALLOWED if seat is None else places.check.instance(seat)
    if answer is Access.UNKNOWN:
        return {"ok": False, "reason": "membership_unavailable", "instance_id": p["instance_id"]}
    # MUTATION: answer the agent here and test_read_accounts' stranger reads another account's agent.
    return None if answer is Access.ALLOWED else {"found": False, "instance_id": p["instance_id"]}


@method("runtime.persona.instance.detail", tier=TIER_READ)
def instance_detail(rid, params, context=None):
    def read(p):
        from agent_runtime.agent_views import ChatUnavailable, persona_instance_detail_for_id
        from agent_runtime.prompt_observability import _SkillObservabilityResolver

        _console_text(p, "instance_id", required=True)
        _console_text(p, "session_id")
        if (refused := _agent_refused(p, context)) is not None:
            return refused
        try:
            result = persona_instance_detail_for_id(
                p["instance_id"], session_id=p.get("session_id"), reader=artifact_reader(p, context),
                client_scope=p.get("client_scope"), authority=getattr(context, "authority", None),
                skill_resolver=_SkillObservabilityResolver(root_registries=None))
        except ChatUnavailable:
            return {"ok": False, "reason": "chat_unavailable", "instance_id": p["instance_id"]}
        if result is None:
            return {"found": False, "instance_id": p["instance_id"]}
        _chrome_for(context, p.get("session_id"), result)
        return result
    return _operation(rid, params, context, "runtime.persona.instance.detail", read)


def _chrome_for(context, session_id, result) -> None:
    """The chat's Chrome is offered only to who may connect it."""
    from agent_runtime.chat_tools import refused_chrome
    from agent_runtime.rpc_methods.operator_inspection import chat_in_a_discussion
    from agent_runtime.serve_methods import is_machine_owner

    surface = (result.get("turn_tool_context") or {}).get("tool_surface") or {}
    if (surface.get("chrome") or {}).get("state") != "can_connect":
        return
    if context is None or not is_machine_owner(context.caller):
        surface["chrome"] = refused_chrome("only_on_this_computer")
    elif session_id and chat_in_a_discussion(session_id, context):
        surface["chrome"] = refused_chrome("chat_in_a_discussion")


@method("runtime.prompt_observability.agent", tier=TIER_READ)
def prompt_observability_agent(rid, params, context=None):
    """One agent's ``prompt_observability`` section, built when its panel opens, in its chat ``session_id`` (else the
    newest one the asker may read).

    Owner ruling 2026-11-22: the section leaves the agent-list frame and is built for one agent, on open. TIER_READ: the same
    exposure the frame section had. A miss is ``{"found": false, "instance_id": …}``."""
    def read(p):
        from agent_runtime.prompt_observability import prompt_observability_for_instance
        _console_text(p, "instance_id", required=True)
        _console_text(p, "session_id")
        if (refused := _agent_refused(p, context)) is not None:
            return refused
        result = prompt_observability_for_instance(p["instance_id"], session_id=p.get("session_id"),
                                                   reader=artifact_reader(p, context))
        if result is None:
            return {"found": False, "instance_id": p["instance_id"]}
        return result
    return _operation(rid, params, context, "runtime.prompt_observability.agent", read)


@method("runtime.skills.catalog", tier=TIER_READ)
def skills_catalog(rid, params, context=None):
    def read(p):
        from agent_runtime.prompt_observability import (
            materialize_prompt_skills_catalogs, own_chats_skills_catalog, skills_catalog_by_hash)
        _console_text(p, "content_hash", required=True)
        reader = artifact_reader(p, context)
        if reader.unbounded:
            result = skills_catalog_by_hash(p["content_hash"], materialize=materialize_prompt_skills_catalogs)
        else:
            result = own_chats_skills_catalog(p["content_hash"], reader=reader, readable=readable_agents(p, context))
        return {"hash": p["content_hash"], "found": result is not None, "skills": result or []}
    return _operation(rid, params, context, "runtime.skills.catalog", read)


def _toolset_persona(params):
    """The persona ``params["persona_id"]`` names, or ``None`` when the store has none."""
    from agent_runtime.agents import AgentStore
    try:
        return AgentStore().get(params["persona_id"])
    except (FileNotFoundError, KeyError):
        return None


def _toolset_approve(params):
    """Switch one of a persona's toolsets on or off, or ``toolsets`` together; a typed refusal is ``data.reason``."""
    from agent_runtime import chat_tools

    _console_text(params, "persona_id", required=True)
    several = params.get("toolsets")
    if several is None:
        _console_text(params, "toolset", required=True)
    elif "toolset" in params or not (isinstance(several, list) and several
                                     and all(isinstance(name, str) and name.strip() for name in several)):
        raise ValueError("toolsets")
    _console_text(params, "reason")
    if params.get("mode") not in chat_tools.TOOLSET_APPROVAL_MODES:
        raise ValueError("mode")
    persona = _toolset_persona(params)
    if persona is None:
        return {"ok": False, "reason": "persona_not_found", "persona_id": params["persona_id"]}
    return chat_tools.approve_persona_toolset(persona, several or params["toolset"], mode=params["mode"],
                                              reason=params.get("reason") or "")


def _no_such_persona(rid, _key, persona_id):
    return err(rid, ERR_CONFLICT, "The operation was refused.",
               {"ok": False, "reason": "persona_not_found", "persona_id": persona_id})


def _agents_switched_with(persona):
    """``(canonical id, agent)`` of every live agent one of *persona*'s switches holds for."""
    from agent_runtime.agent_views import offered_persona_instances
    from agent_runtime.agents import instances_by_identity
    from agent_runtime.chat_tools import personas_sharing_switches

    sharing = {other.id for other in personas_sharing_switches(persona)}
    return [(id_, agent) for id_, agent in instances_by_identity(offered_persona_instances()) if agent.persona_id in sharing]


def _switched(params):
    # MUTATION: answer () and test_a_switch_is_refused_through_another_persona_of_the_profile's stranger switches it.
    persona = _toolset_persona(params) if isinstance(params.get("persona_id"), str) else None
    return {"persona_id": [id_ for id_, _ in _agents_switched_with(persona)] if persona is not None else ()}


@method("runtime.persona.toolset.approve", tier=TIER_CONSOLE)
@changes("persona_id", holds=_switched, missing=_no_such_persona)
def toolset_approve(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.toolset.approve", _toolset_approve)


def _toolset_list(params, readable):
    """One persona's toolsets, each on or off, and the agents a switch holds for: those the asker may see by id, the
    others as a number. An unknown persona is ``persona_not_found``."""
    from agent_runtime import chat_tools

    _console_text(params, "persona_id", required=True)
    if not client_scope_param(params)[0]:
        raise ValueError("client_scope")
    persona = _toolset_persona(params)
    if persona is None:
        return {"ok": False, "reason": "persona_not_found", "persona_id": params["persona_id"]}
    agents = _agents_switched_with(persona)
    # MUTATION: name them all and test_a_switch_names_whom_it_holds_for tells the stranger of the team's agent.
    seen = [id_ for id_, agent in agents if readable(agent)]
    return {**chat_tools.persona_toolset_offers(persona), "shared_with": seen, "agents_unseen": len(agents) - len(seen)}


@method("runtime.persona.toolset.list", tier=TIER_CONSOLE)
def toolset_list(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.toolset.list",
                      lambda p: _toolset_list(p, readable_agents(p, context)))


def _exact(params, allowed):
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ValueError(unknown[0])


def _flags(params, *names):
    for name in names:
        if name in params and type(params[name]) is not bool:
            raise ValueError(name)


@method("runtime.persona.instance.update_profile", tier=TIER_CONSOLE)
@changes("persona_instance_id")
def instance_update_profile(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.persona.instance.update_profile")


@method("runtime.persona.set_skills", tier=TIER_CONSOLE)
def persona_set_skills(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.persona.set_skills")


@method("runtime.persona.update_profile", tier=TIER_CONSOLE)
def persona_update_profile(rid, params, context=None):
    return edit_reply(rid, params, context, "runtime.persona.update_profile")


def _skills_sync(params):
    from dataclasses import asdict

    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.skills import sync_harness_skills

    _exact(params, frozenset({"active_profile_only"}))
    _flags(params, "active_profile_only")
    results = sync_harness_skills(personas=ensure_persisted_personas,
                                  active_profile_only=bool(params.get("active_profile_only")))
    # ``ok`` is a RESULT here, never the refusal flag: a skill that failed to install is reported per row.
    return {"installed": [asdict(result) for result in results], "all_ok": all(result.ok for result in results)}


@method("runtime.harness.skills.sync", tier=TIER_CONSOLE, takes_client_scope=False)
def harness_skills_sync(rid, params, context=None):
    """``harness install-harness-skills``'s twin: ``{active_profile_only?}`` -> ``{installed: [{skill, changed,
    ok, …}], all_ok}``. Rewrites this machine's installed Harness skill copies, so local console only."""
    return _operation(rid, params, context, "runtime.harness.skills.sync", _skills_sync)


def flow_notice(facts, context, check):
    """The right to one chart's notice, asked at delivery, and its frame."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.flow_charts import FlowGraphStore, flow_chart_access, owner_instance_id_of
    from agent_runtime.serve_methods import authorize_call
    from agent_runtime.workspace_access import Access

    if not authorize_call(TIER_CONSOLE, context.caller, method="runtime.flow.get").ok:
        return Access.DENIED, None
    stored = FlowGraphStore().get(facts["graph_id"])
    answer = flow_chart_access(facts["graph_id"], check.reader, store=PersonaInstanceStore(), stored=stored, check=check)
    if answer is Access.ALLOWED and (
            stored is None or owner_instance_id_of(str(stored.get("graph_id"))) != facts["owner_instance_id"]):
        answer = Access.MISSING
    return answer, {"jsonrpc": "2.0", "method": "flow_graph.changed",
                    "params": {k: facts[k] for k in ("graph_id", "owner_instance_id", "revision")}}


def _flow_apply(params, *, context):
    import json

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.flow_charts import FlowGraphDocError, ingest_flow_graph

    _exact(params, frozenset({"graph", "expected_revision", "request_id", "client_scope"}))
    expected = params.get("expected_revision")
    if "expected_revision" not in params or (expected is not None and (type(expected) is not int or expected < 1)):
        raise ValueError("expected_revision")
    request_id = params.get("request_id")
    if "request_id" in params and (not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 256):
        raise ValueError("request_id")
    graph = params.get("graph")
    if isinstance(graph, dict):
        text = json.dumps(graph)
    elif isinstance(graph, str) and graph.strip():
        text = graph
    else:
        raise ValueError("graph")
    try:
        return ingest_flow_graph(text, requested_by="operator", reader=artifact_reader(params, context),
                                 expected_revision=expected, request_id=request_id, store=PersonaInstanceStore())
    except FlowGraphDocError as exc:
        return {"ok": False, "reason": "invalid_flow_graph", "error": str(exc)}


@method("runtime.flow.apply", tier=TIER_CONSOLE, takes_client_scope=True)
def flow_apply(rid, params, context=None):
    """``harness flow set --graph``'s twin: ``{graph, expected_revision, request_id?, client_scope?}`` -> the ingest
    report (``graph_id, revision, owner_instance_id, changed_count, failed_count, bound_agent_count, reconciled, …``). An
    invalid document stores nothing and answers 4090 ``invalid_flow_graph``. Local console only: no remote
    surface authors a flow map."""
    return _operation(rid, params, context, "runtime.flow.apply", partial(_flow_apply, context=context))


def _flow_get(params, *, context):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.flow_charts import read_flow_chart

    _exact(params, frozenset({"graph_id", "client_scope"}))
    return read_flow_chart(_console_text(params, "graph_id", required=True), store=PersonaInstanceStore(),
                           reader=artifact_reader(params, context))


@method("runtime.flow.get", tier=TIER_CONSOLE, takes_client_scope=True)
def flow_get(rid, params, context=None):
    """``harness flow show``'s twin: ``{graph_id}`` -> ``{found: true, graph_id, owner_instance_id, revision, doc,
    updated_at}``, the chart as ``runtime.flow.apply`` stored it; a miss is ``{found: false, graph_id}``."""
    return _operation(rid, params, context, "runtime.flow.get", partial(_flow_get, context=context))


def _flow_list(params, *, context):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.flow_charts import read_flow_chart_list

    from agent_runtime.workspace_access import WorkspaceAccessUnknown

    _exact(params, frozenset({"instance_id", "client_scope"}))
    try:
        return {"flow_charts": read_flow_chart_list(store=PersonaInstanceStore(),
                                                   instance_id=_console_text(params, "instance_id", empty_ok=False),
                                                   reader=artifact_reader(params, context))}
    except WorkspaceAccessUnknown:
        return {"ok": False, "reason": "membership_unavailable"}


@method("runtime.flow.list", tier=TIER_CONSOLE, takes_client_scope=True)
def flow_list(rid, params, context=None):
    """``harness flow list``'s twin, lean and scoped: ``{instance_id?}`` -> ``{flow_charts: [{graph_id, revision,
    owner_instance_id, updated_at}]}`` newest first: the charts binding that agent (or its own); unscoped,
    the 5 most recently saved."""
    return _operation(rid, params, context, "runtime.flow.list", partial(_flow_list, context=context))
