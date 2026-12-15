"""Native twins of the Agent Console's local operations, behind existing owners."""
from functools import partial

from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import err, ok, defer_or_inline, ERR_INVALID_PARAMS, ERR_NOT_FOUND, ERR_CONFLICT
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.vocabulary import read_text
from agent_runtime.vocabulary import SUPPORTED_PERMISSION_MODES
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
        except ValueError as exc:
            return err(rid, ERR_INVALID_PARAMS, "Invalid operation parameters.",
                       {"reason": "invalid_parameters", "field": str(exc)})
        except Exception as exc:
            return err(rid, ERR_CONFLICT, "The operation could not complete.",
                       {"reason": "operation_failed", "error_class": type(exc).__name__})
    return defer_or_inline(rid, name, context, execute)


def _console_model(params, instance):
    from hermes_cli.harness_parts.persona.model_and_skills_commands import model_operation_result
    _console_text(params, "persona_instance_id" if instance else "persona_id", required=True)
    for key in ("model", "provider", "reasoning_effort", "issued_at"):
        _console_text(params, key)
    if "use_default" in params and type(params["use_default"]) is not bool:
        raise ValueError("use_default")
    return model_operation_result(params, instance=instance)


@method("runtime.persona.instance.set_model", tier=TIER_CONSOLE)
def instance_model(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.instance.set_model", lambda p: _console_model(p, True))


@method("runtime.persona.set_model", tier=TIER_CONSOLE)
def persona_model(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.set_model", lambda p: _console_model(p, False))


def _context_switches(params):
    from hermes_cli.harness_parts.persona.context_memory_commands import CONTEXT_SWITCHES, context_operation_result
    _console_text(params, "persona_id", required=True)
    for key in CONTEXT_SWITCHES:
        if params.get(key) is not None and type(params[key]) is not bool:
            raise ValueError(key)
    return context_operation_result(params)


@method("runtime.persona.set_context", tier=TIER_CONSOLE)
def persona_context(rid, params, context=None):
    """Plan chat-lane-context-and-memory-gaps R1: ``persona set-context``'s wire twin."""
    return _operation(rid, params, context, "runtime.persona.set_context", _context_switches)


def _permission_subject(subject):
    """``(persona, refusal)`` for the conversation ``subject`` names: a profile conversation has no persona."""
    from agent_runtime import chat_tools

    if chat_tools.is_profile_subject(subject):
        from hermes_cli.profiles import profile_exists

        name = chat_tools.profile_subject_name(subject)
        return None, (None if profile_exists(name) else {"ok": False, "error": f"profile not found: {name}"})
    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.agents import persona_by_id

    persona = persona_by_id(load_agent_runtime_config(), subject)
    return persona, (None if persona is not None else {"ok": False, "error": f"persona not found: {subject}"})


def _permission(params, preview):
    from agent_runtime import chat_tools

    for key in ("persona_id", "session_id"):
        _console_text(params, key, required=True)
    _console_text(params, "reason", required=not preview)
    _console_text(params, "expires_at")
    if params.get("mode") not in SUPPORTED_PERMISSION_MODES:
        raise ValueError("mode")
    for key in ("ttl_seconds", "turns"):
        if params.get(key) is not None and (type(params[key]) is not int or params[key] < 1):
            raise ValueError(key)
    persona, refusal = _permission_subject(params["persona_id"])
    if refusal is not None:
        return refusal
    session_id, mode = params["session_id"], params.get("mode") or ""
    if preview and persona is None:
        return chat_tools.profile_permission_preview(params["persona_id"], session_id=session_id, permission_mode=mode)
    if preview:
        return chat_tools.persona_tool_diff(persona, session_id=session_id, permission_mode=mode,
                                            explain_mcp=True, explain_envelope=True)
    return chat_tools.set_chat_permission(
        params["persona_id"] if persona is None else persona.id, persona, session_id=session_id, mode=mode,
        reason=params.get("reason") or "", expires_at=params.get("expires_at"),
        ttl_seconds=params.get("ttl_seconds"), turns=params.get("turns"))


@method("runtime.persona.permission.preview", tier=TIER_CONSOLE)
def permission_preview(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.permission.preview", lambda p: _permission(p, True))


@method("runtime.persona.permission.set", tier=TIER_CONSOLE)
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


@method("runtime.persona.instance.detail", tier=TIER_READ)
def instance_detail(rid, params, context=None):
    def read(p):
        from agent_runtime.agents import persona_instance_detail_for_id
        _console_text(p, "instance_id", required=True)
        result = persona_instance_detail_for_id(p["instance_id"])
        if result is None:
            return {"found": False, "instance_id": p["instance_id"]}
        return result
    return _operation(rid, params, context, "runtime.persona.instance.detail", read)


@method("runtime.prompt_observability.agent", tier=TIER_READ)
def prompt_observability_agent(rid, params, context=None):
    """One agent's ``prompt_observability`` section, built when its panel opens.

    Owner ruling 2026-11-22: the section leaves the agent-list frame and is built for one agent, on open. TIER_READ: the same
    exposure the frame section had. A miss is ``{"found": false, "instance_id": …}``."""
    def read(p):
        from agent_runtime.prompt_observability import prompt_observability_for_instance
        _console_text(p, "instance_id", required=True)
        result = prompt_observability_for_instance(p["instance_id"], reader=artifact_reader(p, context))
        if result is None:
            return {"found": False, "instance_id": p["instance_id"]}
        return result
    return _operation(rid, params, context, "runtime.prompt_observability.agent", read)


@method("runtime.skills.catalog", tier=TIER_READ)
def skills_catalog(rid, params, context=None):
    def read(p):
        from agent_runtime.prompt_observability import materialize_prompt_skills_catalogs, skills_catalog_by_hash
        _console_text(p, "content_hash", required=True)
        reader = artifact_reader(p, context)
        if reader.operator:
            result = skills_catalog_by_hash(p["content_hash"], materialize=materialize_prompt_skills_catalogs)
        else:
            result = skills_catalog_by_hash(p["content_hash"], admits=reader.admits)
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
    """Grant or revoke one persona's opt-in to a bundled-disabled toolset; a typed refusal is ``data.reason``."""
    from agent_runtime import chat_tools

    for key in ("persona_id", "toolset"):
        _console_text(params, key, required=True)
    _console_text(params, "reason")
    if params.get("mode") not in chat_tools.TOOLSET_APPROVAL_MODES:
        raise ValueError("mode")
    persona = _toolset_persona(params)
    if persona is None:
        return {"ok": False, "reason": "persona_not_found", "persona_id": params["persona_id"]}
    return chat_tools.approve_persona_toolset(persona, params["toolset"], mode=params["mode"],
                                              reason=params.get("reason") or "")


@method("runtime.persona.toolset.approve", tier=TIER_CONSOLE)
def toolset_approve(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.toolset.approve", _toolset_approve)


def _toolset_list(params):
    """The opt-in toolsets this edition offers one persona; an unknown persona is ``persona_not_found``."""
    from agent_runtime import chat_tools

    _console_text(params, "persona_id", required=True)
    persona = _toolset_persona(params)
    if persona is None:
        return {"ok": False, "reason": "persona_not_found", "persona_id": params["persona_id"]}
    return chat_tools.persona_toolset_offers(persona)


@method("runtime.persona.toolset.list", tier=TIER_CONSOLE)
def toolset_list(rid, params, context=None):
    return _operation(rid, params, context, "runtime.persona.toolset.list", _toolset_list)


# ── persona and skills: the argv verbs Eternia ran as a command line (RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-
# CALL-ON-THE-RUNNING-HERMES). Each runs the argv handler's own code through the operation-result sink, so the
# store write, the refusals and the reply are that verb's; ``ok: false`` answers 4090 with the payload as data.

_UPDATE_PROFILE_PARAMS = frozenset({"persona_instance_id", "display_name", "current_chat_goal", "goal_id",
                                    "skills", "clear_skills", "inherit_skills"})
_SET_SKILLS_PARAMS = frozenset({"persona_id", "skills", "clear_skills", "issued_at"})


def _exact(params, allowed):
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ValueError(unknown[0])


def _skill_list(params):
    """``skills``: absent/null (no opinion) or a list of id strings — never a bare string, which the argv
    path would have read as one skill per flag."""
    raw = params.get("skills")
    if raw is None:
        return
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValueError("skills")


def _flags(params, *names):
    for name in names:
        if name in params and type(params[name]) is not bool:
            raise ValueError(name)


def _update_profile(params):
    from hermes_cli.harness_parts.persona.instance_commands import update_profile_operation_result

    _exact(params, _UPDATE_PROFILE_PARAMS)
    _console_text(params, "persona_instance_id", required=True)
    for key in ("display_name", "goal_id"):
        _console_text(params, key)
    # A blank goal is a deliberate clear (the store keeps "" as no goal), so it is text, empty allowed.
    _console_text(params, "current_chat_goal")
    _skill_list(params)
    _flags(params, "clear_skills", "inherit_skills")
    return update_profile_operation_result(params)


@method("runtime.persona.instance.update_profile", tier=TIER_CONSOLE, takes_client_scope=False)
def instance_update_profile(rid, params, context=None):
    """``harness persona instance update-profile``'s twin: ``{persona_instance_id, display_name?,
    current_chat_goal?, goal_id?, skills?: [id], clear_skills?, inherit_skills?}`` -> the argv payload
    (``ok, persona_instance_id, persona_id, backing_profile, updated_instance, next_expected``). An absent
    ``skills`` leaves the overrides alone; ``[]`` is never sent for "no opinion"."""
    return _operation(rid, params, context, "runtime.persona.instance.update_profile", _update_profile)


def _persona_template_skills(params):
    from hermes_cli.harness_parts.persona.model_and_skills_commands import set_skills_operation_result

    _exact(params, _SET_SKILLS_PARAMS)
    _console_text(params, "persona_id", required=True)
    _console_text(params, "issued_at")
    _skill_list(params)
    _flags(params, "clear_skills")
    return set_skills_operation_result(params)


@method("runtime.persona.set_skills", tier=TIER_CONSOLE, takes_client_scope=False)
def persona_set_skills(rid, params, context=None):
    """``harness persona set-skills``'s twin: ``{persona_id, skills?: [id], clear_skills?, issued_at?}`` -> the
    argv payload (``ok, status, applied, changed, scope, cleared, persona_id, applied_to_persona_id, skills,
    unresolved, persistence, next_expected``). Its typed refusals (``nothing_to_write``, ``conflicting_args``,
    ``persona_not_found`` …) ride the 4090 payload."""
    return _operation(rid, params, context, "runtime.persona.set_skills", _persona_template_skills)


def _skills_sync(params):
    from dataclasses import asdict

    from agent_runtime.skills import sync_harness_skills

    _exact(params, frozenset({"active_profile_only"}))
    _flags(params, "active_profile_only")
    results = sync_harness_skills(active_profile_only=bool(params.get("active_profile_only")))
    # ``ok`` is a RESULT here, never the refusal flag: a skill that failed to install is reported per row.
    return {"installed": [asdict(result) for result in results], "all_ok": all(result.ok for result in results)}


@method("runtime.harness.skills.sync", tier=TIER_CONSOLE, takes_client_scope=False)
def harness_skills_sync(rid, params, context=None):
    """``harness install-harness-skills``'s twin: ``{active_profile_only?}`` -> ``{installed: [{skill, changed,
    ok, …}], all_ok}``. Rewrites this machine's installed Harness skill copies, so local console only."""
    return _operation(rid, params, context, "runtime.harness.skills.sync", _skills_sync)


def _flow_apply(params):
    import json

    from agent_runtime.board import FlowGraphDocError, ingest_flow_graph

    _exact(params, frozenset({"graph"}))
    graph = params.get("graph")
    if isinstance(graph, dict):
        text = json.dumps(graph)
    elif isinstance(graph, str) and graph.strip():
        text = graph
    else:
        raise ValueError("graph")
    try:
        return ingest_flow_graph(text, requested_by="operator")
    except FlowGraphDocError as exc:
        return {"ok": False, "reason": "invalid_flow_graph", "error": str(exc)}


@method("runtime.flow.apply", tier=TIER_CONSOLE, takes_client_scope=False)
def flow_apply(rid, params, context=None):
    """``harness flow set --graph``'s twin: ``{graph: {graph_id, nodes, edges, …} | JSON text}`` -> the ingest
    report (``graph_id, owner_instance_id, changed_count, failed_count, bound_agent_count, reconciled, …``). An
    invalid document stores nothing and answers 4090 ``invalid_flow_graph``. Local console only: no remote
    surface authors a flow map."""
    return _operation(rid, params, context, "runtime.flow.apply", _flow_apply)


def _flow_get(params):
    from agent_runtime.board import read_flow_chart

    _exact(params, frozenset({"graph_id"}))
    return read_flow_chart(_console_text(params, "graph_id", required=True))


@method("runtime.flow.get", tier=TIER_CONSOLE, takes_client_scope=False)
def flow_get(rid, params, context=None):
    """``harness flow show``'s twin: ``{graph_id}`` -> ``{found: true, graph_id, owner_instance_id, doc,
    updated_at}``, the chart as ``runtime.flow.apply`` stored it; a miss is ``{found: false, graph_id}``."""
    return _operation(rid, params, context, "runtime.flow.get", _flow_get)


def _flow_list(params):
    from agent_runtime.board import read_flow_chart_list

    _exact(params, frozenset({"instance_id"}))
    return {"flow_charts": read_flow_chart_list(instance_id=_console_text(params, "instance_id", empty_ok=False))}


@method("runtime.flow.list", tier=TIER_CONSOLE, takes_client_scope=False)
def flow_list(rid, params, context=None):
    """``harness flow list``'s twin, lean and scoped: ``{instance_id?}`` -> ``{flow_charts: [{graph_id,
    owner_instance_id, updated_at}]}`` newest first: the charts binding that agent (or its own); unscoped,
    the 5 most recently saved."""
    return _operation(rid, params, context, "runtime.flow.list", _flow_list)
