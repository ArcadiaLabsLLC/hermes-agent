"""One review and execution policy for profile changes, including definition file handles."""
from __future__ import annotations

from agent_runtime.agents.characters.character_assignment import CharacterAssignmentChange
from agent_runtime.agents.create.agent_duplicate import name_is_taken
from agent_runtime.agents.create.agent_create.request import AGENT_PLACE_METHOD_PARAMS
from agent_runtime.agents.identity.edits.contracts import (
    ART, BODIES, EDIT_METHOD_PARAMS, SETTINGS, AgentEditRefused, Edit, fingerprint, nonblank, require_shape,
)
from agent_runtime.agents.identity.edits.instructions import validate_instructions
from agent_runtime.agents.identity.edits.profile import Subject
from agent_runtime.agents.identity.edits.receipts import issue, principal, verified
from agent_runtime.agents.identity.persona_assignments.instance_kind import InstanceKind
from agent_runtime.agents.profiles.profile_avatar import portrait_png
from agent_runtime.chats import request_client_scope
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal

__layer__ = "lanes"
_PREVIEW = "runtime.agent.edit.preview"
_ACTIONS = {Edit.DUPLICATE: "copy", Edit.DELETE: "delete", Edit.PLACE: "place"}
_COPYABLE = {Edit.PROFILE, Edit.INSTANCE, Edit.SKILLS, Edit.CONTEXT, Edit.CHARACTER, Edit.APPEARANCE}


def require_access(method, authority, params):
    """*authority* is the serve's ``AuthorizedCaller``, asked again for *method*; the request's client scope after."""
    # MUTATION: skip this check and test_a_guarded_agent_verb_refuses_a_call_with_no_serve_authority sees an edit
    # preview answered with no authority.
    if authority_refusal(authority, method=method, tier=TIER_CONSOLE) is not None:
        raise AgentEditRefused("scope_denied")
    scope = request_client_scope(params)
    principal(authority, scope)
    return scope


def _check_art(method, params, subject):
    record = subject.instance or subject.persona
    if params.get("kind") != subject.kind or params.get("id") != record.id or subject.kind == "profile":
        raise AgentEditRefused("target_mismatch")
    if method == Edit.APPEARANCE:
        portrait = params.get("portrait")
        if not subject.instance or not isinstance(portrait, dict):
            raise AgentEditRefused("field_scope_invalid", -32602)
        if portrait.get("mode") == "custom":
            if not subject.target["profile_id"]:
                raise AgentEditRefused("profile_missing", 4001)
            require_shape(portrait, ("mode", "data_base64"))
            portrait_png(portrait.get("data_base64"))
        elif portrait != {"mode": "character"}:
            raise AgentEditRefused("invalid_avatar", -32602)
    change = CharacterAssignmentChange(params.get("expected_revision"), params.get("mode"),
                                       params.get("asset_reference"), params.get("operation_id"),
                                       restore_previous=method == Edit.RESTORE)
    if method != Edit.APPEARANCE:
        change.apply(record.character_assignment, persona=subject.instance is None)
    elif (record.character_assignment or {}).get("operation_id") != change.operation_id:
        change.apply(record.character_assignment)
    return {"character", "portrait"} if method == Edit.APPEARANCE else {"character"}


def _check_profile(params):
    if ("instructions" in params) == ("display_name" in params):
        raise AgentEditRefused("field_scope_invalid", -32602)
    if "instructions" in params:
        validate_instructions(params["instructions"])
        return {"instructions"}
    nonblank(params.get("display_name"), "display_name", 120)
    return {"display_name"}


def _check_settings(method, params, subject):
    from agent_runtime.agents.identity.edits.settings import validate_settings
    refusal = validate_settings(method, params)
    if refusal:
        reason = refusal.get("error_code", "invalid_params")
        raise AgentEditRefused(reason, **{k: v for k, v in refusal.items() if k != "reason"})
    if method == Edit.INSTANCE and params["persona_instance_id"] != subject.target["persona_instance_id"]:
        raise AgentEditRefused("target_mismatch")
    fields = {"display_name", "goal_id", "current_chat_goal"}.intersection(params)
    if params.get("skills") is not None or params.get("clear_skills") or params.get("inherit_skills"):
        fields.add("skills")
    if method == Edit.CONTEXT:
        fields.add("context")
    return fields


def _check_duplicate(params, subject):
    name = params.get("name")
    if not isinstance(name, str) or len(name) > 120:
        raise AgentEditRefused("invalid_params", -32602)
    if not name.strip():
        raise AgentEditRefused("agent_name_required", -32602)
    if name_is_taken(name):
        raise AgentEditRefused("agent_name_taken")
    if params.get("instance_id") != subject.target["persona_instance_id"]:
        raise AgentEditRefused("target_mismatch")
    if subject.instance and InstanceKind.of(subject.instance.id, subject.persona.id) is not InstanceKind.PLACED:
        raise AgentEditRefused("reserved_channel")
    return set()


def _check_place(params, subject):
    from agent_runtime.agents.create.agent_create.request import normalize_agent_create
    from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid
    try:
        request = normalize_agent_create(params, persona=subject.persona)
    except AgentCreateInvalid as exc:
        raise AgentEditRefused(exc.reason, -32602) from exc
    fields = {"skills"} if request.skills is not None else set()
    name = request.display_name
    if name and name.casefold() != subject.persona.display_name.casefold():
        fields.add("display_name")
    return fields


def _check_delete(params):
    if not isinstance(params.get("correlation_id"), (str, type(None))):
        raise AgentEditRefused("invalid_params", -32602)
    return set()


def _check_avatar(params, subject):
    if not params.get("profile") or params["profile"] != subject.target["profile_id"]:
        raise AgentEditRefused("target_mismatch")
    if "expected_handle" not in params:
        raise AgentEditRefused("invalid_avatar", -32602)
    portrait_png(params.get("data_base64"))
    return {"avatar"}


def _check_file(params, subject):
    require_shape(params, BODIES[Edit.FILE], ("handle", "resource_id", "text"))
    if not subject.target["profile_id"] or not isinstance(params["text"], str):
        raise AgentEditRefused("field_scope_invalid", -32602)
    return {"soul"}


_VALIDATORS = {
    **dict.fromkeys(SETTINGS, _check_settings),
    **dict.fromkeys(ART, _check_art),
    Edit.PROFILE: lambda _, params, subject: _check_profile(params),
    Edit.AVATAR: lambda _, params, subject: _check_avatar(params, subject),
    Edit.FILE: lambda _, params, subject: _check_file(params, subject),
    Edit.DELETE: lambda _, params, subject: _check_delete(params),
    Edit.PLACE: lambda _, params, subject: _check_place(params, subject),
    Edit.DUPLICATE: lambda _, params, subject: _check_duplicate(params, subject),
}


_REVIEW_PARAMS = {**BODIES, Edit.PLACE: set(AGENT_PLACE_METHOD_PARAMS) - {"client_scope", "review"}}
_SCOPES = {Edit.INSTANCE: "instance", Edit.FILE: "profile", Edit.AVATAR: "profile"}
_FLEXIBLE = ART | {Edit.DUPLICATE}


def validate_intent(method, params, subject, profile, *, scope):
    require_shape(params, _REVIEW_PARAMS[method])
    if method not in {Edit.AVATAR, Edit.FILE, Edit.INSTANCE} and params.get("persona_id") != subject.persona.id:
        raise AgentEditRefused("target_mismatch")
    if method not in _FLEXIBLE and subject.kind != _SCOPES.get(method, "persona"):
        raise AgentEditRefused("field_scope_invalid", -32602)
    fields = _VALIDATORS[method](method, params, subject)
    if method == Edit.INSTANCE and "goal_id" in fields:
        from agent_runtime.chats import MissionRefused, require_mission_goal

        try:
            require_mission_goal(params["goal_id"], scope, previous=subject.instance.goal_id)
        except MissionRefused as exc:
            raise AgentEditRefused(exc.reason, code=exc.code) from exc
    # A character saved alongside the portrait may be unchanged. Only an
    # actual character change can make this a resettable edit.
    if "character" in fields and "portrait" in fields:
        current = profile["assignment"] or {}
        if all(params.get(k) == current.get(k) for k in ("mode", "asset_reference")):
            fields.discard("character")
    return fields


def decision(method, subject, profile, fields):
    offer = profile["actions"][_ACTIONS.get(method, "edit")]
    reason = offer["reason"]
    copyable = method in _COPYABLE and profile["actions"]["copy"]["allowed"]
    if reason:
        if reason == "persona_not_persisted" and copyable:
            return "copy_required", reason, ["independent_copy", "cancel"], []
        return "refuse", reason, ["cancel"], []
    impact = profile["impact"]
    if not impact["known"]:
        return "refuse", "impact_unknown", ["cancel"], []
    warnings = []
    if any(profile["fields"].get(field, {}).get("reset_on_update") for field in fields):
        warnings.append("shipped_update_reset")
    if impact["affects_other_realms"]:
        warnings.append("shared_across_realms")
    if impact["affects_other_personas"]:
        warnings.append("shared_profile")
    if method == Edit.DUPLICATE and subject.instance:
        warnings.append("move_instance_with_chats")
    choices = ["as_asked"]
    if copyable and warnings:
        choices.append("independent_copy")
    choices.append("cancel")
    return ("confirm" if warnings else "allow"), next(iter(warnings), None), choices, warnings


def _check_copy(plan, choices, subject, params):
    if "independent_copy" not in choices:
        raise AgentEditRefused("choice_not_allowed")
    require_shape(plan, ("mode", "name", "workspace_id", "realm_id", "position"), ("name", "mode"))
    name = nonblank(plan["name"], "name", 120)
    if params.get("display_name", name) != name:
        raise AgentEditRefused("target_mismatch")
    if name_is_taken(name):
        raise AgentEditRefused("agent_name_taken")
    if not subject.instance:
        if plan != {"mode": "persona", "name": name}:
            raise AgentEditRefused("field_scope_invalid", -32602)
        return
    if plan["mode"] != "new_seat":
        raise AgentEditRefused("instance_required")
    workspace = WorkspaceStore().get(nonblank(plan.get("workspace_id"), "workspace_id"))
    if getattr(workspace, "archived", False) or plan.get("realm_id", workspace.realm_id) != workspace.realm_id:
        raise AgentEditRefused("workspace_realm_mismatch")
    if "position" in plan:
        import math
        position = plan["position"]
        if not isinstance(position, list) or len(position) != 2 or not all(
            type(v) in (float, int) and math.isfinite(v) for v in position
        ):
            raise AgentEditRefused("position_invalid", -32602)


def _placement_revision(subject, params, profile):
    # A first seat legitimately adds its own realm to the inventory. Only an
    # owned, inserted reservation can resume against this narrower proof.
    workspace = WorkspaceStore().get(params["workspace_id"])
    if workspace.archived or params.get("realm_id", workspace.realm_id) != workspace.realm_id:
        raise AgentEditRefused("workspace_realm_mismatch")
    return fingerprint([subject.target, profile["skills"], profile["display_name"], profile["fields"],
                        profile["context"], profile["instructions"], profile["assignment"], profile["avatar_handle"],
                        subject.shipped.version if subject.shipped else None, workspace.id, workspace.realm_id])


def preview_agent_edit(params, *, authority):
    require_shape(params, EDIT_METHOD_PARAMS[_PREVIEW], ("subject",))
    scope = require_access(_PREVIEW, authority, params)
    subject = Subject.from_wire(params["subject"])
    profile = subject.profile(authority, scope)
    answer = {"target": subject.target, "profile": profile, "impact": profile["impact"],
              "decision": "allow", "reason": None, "choices": [], "warnings": [],
              "review_token": None, "expires_at": None}
    if "intent" not in params:
        if params.get("copy") is not None:
            raise AgentEditRefused("invalid_params", -32602)
        return answer
    intent = params["intent"]
    require_shape(intent, ("method", "params"), ("method", "params"))
    try:
        method = Edit(intent["method"])
    except ValueError as exc:
        raise AgentEditRefused("invalid_params", -32602, field="method") from exc
    require_access(method, authority, params)
    if params.get("expected_profile_revision") != profile["revision"]:
        raise AgentEditRefused("stale_profile_revision")
    fields = validate_intent(method, intent["params"], subject, profile, scope=scope)
    status, reason, choices, warnings = decision(method, subject, profile, fields)
    answer.update(decision=status, reason=reason, choices=choices, warnings=warnings)
    if status == "refuse":
        return answer
    plan = params.get("copy")
    if plan is not None:
        _check_copy(plan, choices, subject, intent["params"])
    if status == "copy_required" and plan is None:
        return answer
    placement = _placement_revision(subject, intent["params"], profile) if method == Edit.PLACE else None
    token, expires = issue({"placement": placement, "actor": principal(authority, scope), "target": subject.target,
                            "revision": profile["revision"], "intent": fingerprint(intent),
                            "choices": ["independent_copy" if plan else "as_asked"], "copy": plan})
    return {**answer, "review_token": token, "expires_at": expires}


def check_review(method, params, subject, profile, authority, scope, review, *, ticket=None, resume=False):
    fields = validate_intent(method, params, subject, profile, scope=scope)
    status, reason, choices, _ = decision(method, subject, profile, fields)
    if status == "refuse":
        raise AgentEditRefused(reason)
    if review is None:
        if status != "allow":
            raise AgentEditRefused("review_required", decision=status, warning=reason)
        return fields
    ticket = ticket or verified(review)
    if ticket["actor"] != principal(authority, scope) or ticket["target"] != subject.target:
        raise AgentEditRefused("target_mismatch")
    if ticket["intent"] != fingerprint({"method": method, "params": params}):
        raise AgentEditRefused("review_invalid")
    stale = ticket["revision"] != profile["revision"]
    if method == Edit.PLACE:
        mismatch = ticket["placement"] != _placement_revision(subject, params, profile)
        stale = mismatch or (stale and not resume)
    if stale or review["choice"] not in choices:
        raise AgentEditRefused("review_stale")
    return fields


def authorize_placement(params, *, authority, resume=False, live_only=False, step=False):
    """The place admission. *step* is a place that is a step of an already-decided call (``place_agent_seat``):
    no call check, the target checks only, with *authority* (the outer call's, or none for a runtime step) kept
    for the review's actor."""
    from agent_runtime.agents.identity.actions import action_target_refusal, authorize_action_ids
    if step:
        scope = request_client_scope(params)
        reason = action_target_refusal("place", params["persona_id"], client_scope=scope)
    else:
        scope = require_access(Edit.PLACE, authority, params)
        reason = authorize_action_ids("place", params["persona_id"], authority=authority, client_scope=scope)
    if reason:
        raise AgentEditRefused(reason)
    if live_only:
        return
    if params.get("skills") is None and "review" not in params:
        from agent_runtime.agents.create.bundled_agents.catalog import shipped_agent
        if not (params.get("display_name") and shipped_agent(params["persona_id"])):
            return
    subject = Subject.load(params["persona_id"])
    body = {k: v for k, v in params.items() if k not in {"review", "client_scope"}}
    check_review(Edit.PLACE, body, subject, subject.profile(authority, scope), authority, scope, params.get("review"), resume=resume)
