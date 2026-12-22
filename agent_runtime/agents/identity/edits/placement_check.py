"""May this agent be placed: the place admission, whole, and the review check every agent edit shares.

``runtime.agent.place`` and each step that seats an agent ask :func:`authorize_placement` directly. ``admission``
validates the other edits and settles their reviews through :func:`settle_review`, so one signed review is judged one
way.
"""
from __future__ import annotations

from agent_runtime.agents.create.agent_create.request import AGENT_PLACE_METHOD_PARAMS
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, Edit, fingerprint, require_shape
from agent_runtime.agents.identity.edits.profile import Subject
from agent_runtime.agents.identity.edits.receipts import principal, verified
from agent_runtime.chats import request_client_scope
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal

__layer__ = "lanes"
_ACTIONS = {Edit.DUPLICATE: "copy", Edit.DELETE: "delete", Edit.PLACE: "place"}
_COPYABLE = {Edit.PROFILE, Edit.INSTANCE, Edit.SKILLS, Edit.CONTEXT, Edit.CHARACTER, Edit.APPEARANCE}
PLACE_PARAMS = set(AGENT_PLACE_METHOD_PARAMS) - {"client_scope", "review"}


def require_access(method, authority, params):
    """*authority* is the serve's ``AuthorizedCaller``, asked again for *method*; the request's client scope after."""
    # MUTATION: skip this check and test_a_guarded_agent_verb_refuses_a_call_with_no_serve_authority sees an edit
    # preview answered with no authority.
    if authority_refusal(authority, method=method, tier=TIER_CONSOLE) is not None:
        raise AgentEditRefused("scope_denied")
    scope = request_client_scope(params)
    principal(authority, scope)
    return scope


def check_place(params, subject):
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


def require_subject(params, subject, allowed, *, kind="persona", names_persona=True):
    """An edit's keys, and that it names the persona, and the kind of subject, it was opened on."""
    require_shape(params, allowed)
    if names_persona and params.get("persona_id") != subject.persona.id:
        raise AgentEditRefused("target_mismatch")
    if kind is not None and subject.kind != kind:
        raise AgentEditRefused("field_scope_invalid", -32602)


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


def placement_revision(subject, params, profile):
    # A first seat legitimately adds its own realm to the inventory. Only an
    # owned, inserted reservation can resume against this narrower proof.
    workspace = WorkspaceStore().get(params["workspace_id"])
    if workspace.archived or params.get("realm_id", workspace.realm_id) != workspace.realm_id:
        raise AgentEditRefused("workspace_realm_mismatch")
    return fingerprint([subject.target, profile["skills"], profile["display_name"], profile["fields"],
                        profile["context"], profile["instructions"], profile["assignment"], profile["avatar_handle"],
                        subject.shipped.version if subject.shipped else None, workspace.id, workspace.realm_id])


def settle_review(method, params, subject, profile, authority, scope, review, fields, *, ticket=None, resume=False):
    """*fields*, what the validated intent touches, once the offered decision and the signed review allow it."""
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
        mismatch = ticket["placement"] != placement_revision(subject, params, profile)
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
        from agent_runtime.agents.catalog import shipped_agent
        if not (params.get("display_name") and shipped_agent(params["persona_id"])):
            return
    subject = Subject.load(params["persona_id"])
    body = {k: v for k, v in params.items() if k not in {"review", "client_scope"}}
    profile = subject.profile(authority, scope)
    require_subject(body, subject, PLACE_PARAMS)
    fields = check_place(body, subject)
    settle_review(Edit.PLACE, body, subject, profile, authority, scope, params.get("review"), fields, resume=resume)
