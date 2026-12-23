"""Single checked mutation boundary. A review proves intent, never ongoing access."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from agent_runtime.agents.look.character_assignment_service import (
    restore_character_assignment, write_character_assignment,
)
from agent_runtime.agents.look.agent_portrait import write_agent_appearance
from agent_runtime.agents.create.agent_copy_delete import delete_agent_copy
from agent_runtime.agents.create.agent_duplicate import AGENT_NAME_LOCK, duplicate_agent, name_is_taken
from agent_runtime.agents.catalog import SHIPPED_AGENTS
from agent_runtime.agents.identity.agent_store import AgentStore
from agent_runtime.agents.identity.edits.admission import check_review
from agent_runtime.agents.identity.edit_contracts import (
    BODIES, PROFILE_WRITES, SETTINGS, AgentEditRefused, Edit, nonblank, require_shape,
)
from agent_runtime.agents.identity.edits.copy import copy_target, retarget
from agent_runtime.agents.identity.edits.instructions import save_instructions
from agent_runtime.agents.identity.edits.placement_check import require_access
from agent_runtime.agents.identity.edits.profile import Subject, exact_instance
from agent_runtime.agents.identity.edit_preimage import guard_preimage
from agent_runtime.agents.identity.edits.receipts import EditReceipt, principal, verified
from agent_runtime.agents.identity.request_actor import request_actor
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.profiles.profile_avatar import replace_profile_avatar
from agent_runtime.agents.profiles.profile_context import profile_home_for_token
from agent_runtime.store import agent_create_lock

__layer__ = "lanes"


def _persona_update(subject, body):
    if not subject.persisted:
        raise AgentEditRefused("persona_not_persisted")
    persona = subject.persona
    if "instructions" in body:
        save_instructions(persona, body["instructions"])
    else:
        with agent_create_lock(AGENT_NAME_LOCK):
            name = " ".join(body["display_name"].split())
            if name != persona.display_name and name_is_taken(name, excluding=persona.id):
                raise AgentEditRefused("agent_name_taken")
            persona.display_name = name
            AgentStore().save(persona)
    return {"ok": True, "persona_id": persona.id}


def _apply_settings(method, body):
    from agent_runtime.agents.identity.edits.settings import write_settings
    result = write_settings(method, body)
    if result.get("ok") is False:
        raise AgentEditRefused(result.get("error_code", "operation_failed"),
                               **{k: v for k, v in result.items() if k != "reason"})
    return result


def _seat_subject(body):
    key = body.get("persona_instance_id")
    try:
        seat = exact_instance(key)
    except AgentEditRefused as exc:
        if exc.reason == "instance_not_found":
            raise AgentEditRefused(exc.reason, ok=False, error=f"persona instance not found: {key}") from exc
        raise
    return Subject.load(seat.persona_id, seat)


def _art_subject(body):
    seat = exact_instance(body.get("id")) if body.get("kind") == "instance" else None
    return Subject.load(body.get("persona_id"), seat)


def _avatar_subject(body):
    token = body.get("profile")
    home = profile_home_for_token(token) if isinstance(token, str) else None
    if not home or not home.is_dir():
        raise AgentEditRefused("invalid_profile", -32602)
    owners = _profile_owners(token)
    if len(owners) != 1:
        raise AgentEditRefused("ambiguous_profile_persona")
    return Subject.load(owners[0], kind="profile")


def _duplicate_subject(body):
    seat = exact_instance(body["instance_id"]) if body.get("instance_id") else None
    return Subject.load(body.get("persona_id"), seat)


def _persona_subject(body):
    return Subject.load(body.get("persona_id"))


@dataclass(frozen=True)
class _Section:
    save: Callable
    resolve: Callable = _persona_subject


_SECTIONS = {
    Edit.PROFILE: _Section(lambda body, subject, authority: _persona_update(subject, body)),
    Edit.INSTANCE: _Section(lambda body, subject, authority: _apply_settings(Edit.INSTANCE, body), _seat_subject),
    Edit.CONTEXT: _Section(lambda body, subject, authority: _apply_settings(Edit.CONTEXT, body)),
    Edit.SKILLS: _Section(lambda body, subject, authority: _apply_settings(Edit.SKILLS, body)),
    Edit.CHARACTER: _Section(lambda body, subject, authority: write_character_assignment(body), _art_subject),
    Edit.RESTORE: _Section(lambda body, subject, authority: restore_character_assignment(body), _art_subject),
    Edit.APPEARANCE: _Section(lambda body, subject, authority: write_agent_appearance(body), _art_subject),
    Edit.AVATAR: _Section(lambda body, subject, authority: replace_profile_avatar(body), _avatar_subject),
    Edit.DUPLICATE: _Section(lambda body, subject, authority: duplicate_agent(
        body["persona_id"], body["name"], instance_id=body.get("instance_id")).to_wire(), _duplicate_subject),
    Edit.DELETE: _Section(lambda body, subject, authority: delete_agent_copy(
        body["persona_id"], correlation_id=body.get("correlation_id"), requested_by=request_actor(caller=authority.caller))),
}


def _profile_owners(token):
    return [p.id for p in ensure_persisted_personas() if p.hermes_profile == token]


def _section_reply(result, target, fields, receipt, authority, scope, *, replay=False, copied=False):
    try:
        subject = Subject.from_wire(target)
        profile = subject.profile(authority, scope)
    except Exception as exc:
        raise AgentEditRefused("post_save_unavailable", -32000, committed=True, target=target) from exc
    copy = {key: target[key] for key in ("persona_id", "profile_id", "persona_instance_id")} if copied else None
    if scope is not None and isinstance(result.get("updated_instance"), dict):
        from agent_runtime.chats import readable_chat_ids

        updated = dict(result["updated_instance"], goal_id=profile["goal_id"])
        keys = ("default_chat_session_id", "chat_session_id", "session_id", "loaded_chat_session_id")
        allowed = readable_chat_ids((updated.get(k) for k in keys), client_scope=scope)
        for key in keys:
            if key in updated and updated[key] not in allowed:
                updated[key] = None
        result = {**result, "updated_instance": updated}
    return {**result, "identity": {"request_id": receipt.request_id if receipt else None, "target": target,
                                  "profile": profile, "changed_fields": sorted(fields),
                                  "idempotent_replay": replay, "copy": copy}}


def _replay_section(receipt, authority, scope):
    row = receipt.state
    if row["phase"] != "done":
        raise AgentEditRefused("recovery_required", -32000, phase=row["phase"], rolled_back=False,
                               target=row.get("target"))
    if row.get("deleted"):
        return {**row["result"], "already_deleted": True}
    result = row["result"]
    if row.get("avatar"):
        from agent_runtime.agents.profiles.profile_avatar import profile_avatar_for_token
        result = profile_avatar_for_token(row["target"]["profile_id"])
    return _section_reply(result, row["target"], row["fields"], receipt, authority, scope, replay=True, copied=row["copied"])


def apply_agent_edit(method, params, *, authority):
    method = Edit(method)
    if method not in _SECTIONS:
        raise AgentEditRefused("invalid_params", -32602)
    scope = require_access(method, authority, params)
    body = {k: v for k, v in params.items() if k not in {"review", "client_scope"}}
    review = params.get("review")
    expected = None
    if method in PROFILE_WRITES and "expected_revision" in body:
        expected = nonblank(body.pop("expected_revision"), "expected_revision")
    if method not in SETTINGS:
        require_shape(body, BODIES[method])
    else:
        from agent_runtime.agents.identity.edits.settings import validate_settings
        invalid = validate_settings(method, body)
        if invalid:
            return invalid
    with agent_create_lock("identity-edits"):
        receipt = ticket = None
        if review is not None:
            require_shape(review, ("request_id", "choice", "token"), ("request_id", "choice", "token"))
            receipt = EditReceipt(review["request_id"], principal(authority, scope), method, params)
            if receipt.state:
                return _replay_section(receipt, authority, scope)
            ticket = verified(review)
            if ticket["actor"] != principal(authority, scope):
                raise AgentEditRefused("scope_denied")
        return _commit_section(method, body, review, ticket, receipt, authority, scope, expected)


def _check_revision(expected, current):
    if expected is not None and expected != current:
        raise AgentEditRefused("stale_revision", current_revision=current)


def _commit_section(method, body, review, ticket, receipt, authority, scope, expected):
    try:
        subject = Subject.from_wire(ticket["target"]) if ticket else _SECTIONS[method].resolve(body)
    except AgentEditRefused as exc:
        if method == Edit.DELETE and exc.reason == "persona_not_found" and ticket is None:
            require_shape(body, ("persona_id", "correlation_id"))
            return _SECTIONS[method].save(body, None, authority)
        raise
    if method == Edit.DELETE:
        from agent_runtime.agents.create.agent_delete_plan import _delete_plan
        _delete_plan(subject.persona.id)
    # identity-edits serializes the whole operation. Settings can be no-ops,
    # and a reviewed copy must compare its source before creating anything.
    before = subject.profile(authority, scope)
    copied = bool(ticket and ticket["copy"])
    if ticket or method in SETTINGS:
        _check_revision(expected, before["revision"])
    fields = check_review(method, body, subject, before, authority, scope, review, ticket=ticket)
    if method == Edit.PROFILE and expected is None and ticket is None:
        raise AgentEditRefused("invalid_params", -32602, field="expected_revision")
    if copied:
        subject = copy_target(subject, ticket["copy"], receipt, authority, scope)
        body = retarget(method, body, subject, receipt.request_id)
        before = subject.profile(authority, scope)
        check_review(method, body, subject, before, authority, scope, None)

    def admit_write():
        # For a profile save this runs inside agent_record_write_lock, after
        # check_preimage proved the revision still describes the locked bytes.
        if method == Edit.PROFILE and ticket is None:
            _check_revision(expected, before["revision"])
        if receipt:
            receipt.save("applying", target=subject.target)

    guarded = method in PROFILE_WRITES and not copied
    if not guarded:
        admit_write()
    try:
        principal(authority, scope)
        with guard_preimage(subject.images, before_write=admit_write if guarded else None):
            result = _SECTIONS[method].save(body, subject, authority)
    except Exception as exc:
        if guarded and expected is not None and isinstance(exc, AgentEditRefused) and exc.reason == "review_stale":
            # An independent store write raced the editor. Read the replacement
            # only after leaving the record lock (the projection reads offices).
            current = Subject.from_wire(subject.target).profile(authority, scope)
            raise AgentEditRefused("stale_revision", current_revision=current["revision"]) from exc
        if copied:
            raise AgentEditRefused(getattr(exc, "reason", "recovery_required"), phase="apply",
                                   target=subject.target, rolled_back=False) from exc
        raise
    return _settle_section(method, subject, fields, result, receipt, authority, scope, copied)


def _settle_section(method, subject, fields, result, receipt, authority, scope, copied):
    if method == Edit.DELETE:
        if receipt:
            receipt.save("done", deleted=True, result=result)
        return result
    if method == Edit.DUPLICATE:
        seat = exact_instance(result["instance_id"]) if result.get("instance_id") else None
        subject = Subject.load(result["persona_id"], seat)
        result["target"] = subject.target
        copied = True
    if result.get("applied") is False:
        fields = set()
    if receipt:
        saved = {k: v for k, v in result.items() if k != "data_base64"}
        receipt.save("done", target=subject.target, fields=sorted(fields), copied=copied, result=saved,
                     avatar=method == Edit.AVATAR)
    return _section_reply(result, subject.target, fields, receipt, authority, scope, copied=copied)


def _definition_tokens(path):
    from agent_runtime.agents.shipped_records import _profile_soul_path

    if path.name.casefold() != "soul.md":
        return set(), set()
    root = path.parent.resolve(strict=True)
    # Derive shipped homes from the same mapping used by version reset. A
    # discovery miss or broken active-profile mapping cannot unprotect them.
    shipped = {entry.definition["hermes_profile"] for entry in SHIPPED_AGENTS
               if (soul := _profile_soul_path(entry)) and soul.parent.resolve() == root}
    homes = {p.hermes_profile for p in ensure_persisted_personas() if p.hermes_profile}
    tokens = {token for token in homes if (home := profile_home_for_token(token)) and home.resolve() == root}
    return tokens | shipped, shipped


def authorize_definition_file(path: Path, params: dict, *, authority, commit, replay):
    """Media owns file I/O and invokes this boundary inside its real-path and revision lock."""
    tokens, shipped = _definition_tokens(path)
    review = params.get("review")
    if not tokens:
        if review is not None or replay:
            raise AgentEditRefused("target_mismatch")
        commit()
        return None
    scope = require_access(Edit.FILE, authority, params)
    if review is None and shipped:
        raise AgentEditRefused("review_required")
    with agent_create_lock("identity-edits"):
        owners = {key for token in tokens for key in _profile_owners(token)}
        receipt = ticket = None
        if review is not None:
            require_shape(review, ("token", "request_id", "choice"), ("token", "request_id", "choice"))
            receipt = EditReceipt(review["request_id"], principal(authority, scope), Edit.FILE, params)
            if receipt.state:
                if receipt.state.get("target", {}).get("persona_id") not in owners:
                    raise AgentEditRefused("target_mismatch")
                return _replay_section(receipt, authority, scope)["identity"]
            ticket = verified(review)
            subject = Subject.from_wire(ticket["target"])
            if subject.persona.id not in owners or subject.target["profile_id"] not in tokens:
                raise AgentEditRefused("target_mismatch")
            if shipped and (not subject.shipped or subject.target["profile_id"] not in shipped):
                raise AgentEditRefused("target_mismatch")
        else:
            if len(owners) != 1:
                raise AgentEditRefused("ambiguous_profile_persona")
            subject = Subject.load(next(iter(owners)), kind="profile")
        if replay:
            raise AgentEditRefused("review_stale")
        body = {k: v for k, v in params.items() if k not in {"review", "client_scope"}}
        check_review(Edit.FILE, body, subject, subject.profile(authority, scope), authority, scope, review, ticket=ticket)
        if receipt:
            receipt.save("applying", target=subject.target)
        principal(authority, scope)
        commit()
        if receipt:
            receipt.save("done", result={}, target=subject.target, fields=["soul"], copied=False)
        return _section_reply({}, subject.target, {"soul"}, receipt, authority, scope)["identity"]
