"""Exact edit subjects and an editor-only projection. No profile home or file content escapes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_runtime.agents.characters.character_assignment import effective_assignment
from agent_runtime.agents.create.bundled_agents.catalog import shipped_agent
from agent_runtime.agents.create.bundled_agents.resolve import shipped_reference
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, fingerprint, nonblank, require_shape
from agent_runtime.agents.identity.edits.instructions import read_instructions
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.identity.targets import ExactInstances, TargetRefused, target_for
from agent_runtime.agents.locations import agent_path, persona_instance_path
from agent_runtime.agents.profiles.profile_avatar import handle_for_bytes, read_profile_avatar
from agent_runtime.agents.profiles.profile_context import profile_home_for_token
from agent_runtime.skills import skill_pointers
from agent_runtime.vocabulary import read_json, skill_pointer_row

__layer__ = "lanes"

_TARGET = {"install_id", "kind", "persona_id", "persona_instance_id", "profile_id", "workspace_id", "realm_id"}
_RESET = {
    "persona": {"display_name", "instructions", "skills", "context"},
    "instance": {"display_name", "skills", "character"},
    "profile": {"soul"},
}
_FIELDS = {
    "persona": ("display_name", "instructions", "skills", "context", "character"),
    "instance": ("display_name", "current_chat_goal", "goal_id", "skills", "character", "portrait"),
    "profile": ("avatar", "soul"),
}


def exact_instance(value):
    requested = nonblank(value, "persona_instance_id")
    try:
        canonical, instance = ExactInstances().resolve(requested)
    except TargetRefused as exc:
        raise AgentEditRefused(exc.reason, 4001 if exc.status == "missing" else 4090) from exc
    if requested != canonical or canonical != instance.id:
        raise AgentEditRefused("target_mismatch")
    return instance


def exact_persona(key):
    key = nonblank(key, "persona_id")
    roster = ensure_persisted_personas()
    matches = [p for p in roster if p.id == key]
    if not matches:
        owners = sorted(p.id for p in roster if key.startswith("profile_") and p.hermes_profile == key[8:])
        if len(owners) > 1:
            raise AgentEditRefused("ambiguous_profile_persona", candidates=owners, persona_id=key)
        if owners:
            raise AgentEditRefused("target_mismatch", persona_id=key)
        raise AgentEditRefused("persona_not_found", 4001)
    if len(matches) != 1:
        raise AgentEditRefused("ambiguous_profile_persona")
    return matches[0]


@dataclass(frozen=True)
class Subject:
    persona: Any
    instance: Any
    target: dict
    images: dict | None = None

    @property
    def kind(self):
        return self.target["kind"]

    @property
    def shipped(self):
        return shipped_agent(self.persona.id)

    @property
    def persisted(self):
        if self.images is None:
            return agent_path(self.persona.id).is_file()
        return ("persona", self.persona.id) in self.images

    @classmethod
    def load(cls, key, seat=None, kind=None, expected=None):
        from agent_runtime.agents.identity.agent_store import AgentStore
        persona = exact_persona(key)
        images = {}
        if agent_path(persona.id).is_file():
            raw = read_json(agent_path(persona.id))
            images["persona", persona.id] = fingerprint(raw)
            persona = AgentStore().get(key)
            if persona.id != key:
                raise AgentEditRefused("target_mismatch")
        if seat is not None:
            raw = read_json(persona_instance_path(seat.id))
            images["instance", seat.id] = fingerprint(raw)
            seat = exact_instance(seat.id)
            if seat.persona_id != persona.id:
                raise AgentEditRefused("target_mismatch")
        target = target_for(persona, seat, kind=kind)
        if expected is not None and target != expected:
            reason = "installation_changed" if target["install_id"] != expected.get("install_id") else "target_mismatch"
            raise AgentEditRefused(reason)
        return cls(persona, seat, target, images)

    @classmethod
    def from_wire(cls, target):
        require_shape(target, _TARGET, _TARGET)
        kind = nonblank(target["kind"], "kind")
        if kind not in _FIELDS or not target["install_id"]:
            raise AgentEditRefused("invalid_subject", -32602)
        instance = exact_instance(target["persona_instance_id"]) if kind == "instance" else None
        return cls.load(target["persona_id"], instance, kind, target)

    def fields(self, facts):
        edit = facts["actions"]["edit"]
        reason = None if edit["allowed"] else edit["reason"]
        rows = {}
        for field in _FIELDS[self.kind]:
            refusal = reason
            if self.kind == "persona" and not self.persisted and field != "character":
                refusal = "persona_not_persisted"
            if self.kind == "profile" and not self.target["profile_id"]:
                refusal = "profile_missing"
            rows[field] = {"scope": self.kind, "writable": refusal is None, "reason": refusal,
                           "reset_on_update": bool(self.shipped and field in _RESET[self.kind])}
        return rows

    def profile(self, caller, scope, *, facts=None):
        from agent_runtime.agents.identity.actions import agent_action_facts
        from agent_runtime.chats import visible_goal_ids
        from agent_runtime.vocabulary import STDIO_OWNER
        if facts is None:
            facts = agent_action_facts(self.persona, self.instance, caller=caller or STDIO_OWNER,
                                       client_scope=scope, kind=self.kind)
        persona, seat = self.persona, self.instance
        overrides = seat.skill_overrides if seat else None
        mode = "default" if not seat else "inherit" if overrides is None else "override"
        direct = overrides if seat else persona.skills
        effective = overrides if overrides is not None else persona.skills
        assignment = (seat or persona).character_assignment
        profile = {
            "target": self.target, "display_name": (seat or persona).display_name,
            "persona_display_name": persona.display_name, "current_chat_goal": seat.current_chat_goal if seat else None,
            "goal_id": next(iter(visible_goal_ids([seat.goal_id], scope)), None) if seat else None,
            "instructions": read_instructions(persona),
            "skills": {"mode": mode, "pointers": _skills(direct), "effective": _skills(effective)},
            "context": {"core_context_files": persona.include_core_context_files,
                        "profile_memory": persona.include_profile_memory},
            "effective_assignment": effective_assignment(assignment, persona.character_assignment),
            "assignment": assignment, "character_revision": (assignment or {}).get("revision", 0),
            "avatar_handle": _avatar(self.target["profile_id"]), "fields": self.fields(facts), **facts,
        }
        version = self.shipped.version if self.shipped else None
        profile["revision"] = fingerprint([profile, version, bool(shipped_reference(persona)), self.persisted,
                                            str(persona.skills_override_issued_at), persona.bundled_version,
                                            persona.character_assignment, _skills(persona.skills)])
        return profile


def _skills(skills):
    return [skill_pointer_row(p) for p in skill_pointers(skills or [])]


def _avatar(token):
    if not token:
        return None
    home = profile_home_for_token(token)
    result = read_profile_avatar(home) if home else None
    return handle_for_bytes(result[0]) if isinstance(result, tuple) else None


def definition_review(persona_id, *, caller=None):
    """Identity owns both the public definition target and its current edit revision."""
    subject = Subject.load(persona_id)
    return subject.target, subject.profile(caller, None)["revision"]
