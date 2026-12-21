"""Wire vocabulary and the allowlist of reviewable edits. Never dispatch arbitrary RPCs."""
from __future__ import annotations

import hashlib
import json
from enum import StrEnum

from agent_runtime.vocabulary import Refusal

__layer__ = "policy"


class AgentEditRefused(Refusal, Exception):
    def __init__(self, reason, code=4090, **details):
        self.reason = str(reason)
        self.code = code
        self.data = {"error_code": self.reason, **details, "reason": self.reason}
        super().__init__(self.reason)


class Edit(StrEnum):
    PROFILE = "runtime.persona.update_profile"
    INSTANCE = "runtime.persona.instance.update_profile"
    SKILLS = "runtime.persona.set_skills"
    CONTEXT = "runtime.persona.set_context"
    CHARACTER = "runtime.character.assignment.set"
    RESTORE = "runtime.character.assignment.restore_previous"
    APPEARANCE = "runtime.character.appearance.set"
    AVATAR = "runtime.profiles.avatar.set"
    FILE = "runtime.media.context_file.write"
    DUPLICATE = "runtime.agent.duplicate"
    DELETE = "runtime.agent.delete"
    PLACE = "runtime.agent.place"


SETTINGS = {Edit.INSTANCE, Edit.SKILLS, Edit.CONTEXT}
ART = {Edit.CHARACTER, Edit.RESTORE, Edit.APPEARANCE}
SUBJECT_KEYS = ("kind", "id", "persona_id")
CHOICE_KEYS = (*SUBJECT_KEYS, "expected_revision", "operation_id")
CHARACTER_KEYS = (*CHOICE_KEYS, "mode", "asset_reference")
BODIES = {
    Edit.PROFILE: ("persona_id", "display_name", "instructions"),
    Edit.INSTANCE: ("persona_instance_id", "display_name", "current_chat_goal", "goal_id",
                    "skills", "clear_skills", "inherit_skills"),
    Edit.SKILLS: ("persona_id", "skills", "clear_skills", "issued_at"),
    Edit.CONTEXT: ("persona_id", "core_context_files", "profile_memory"),
    Edit.CHARACTER: CHARACTER_KEYS,
    Edit.RESTORE: CHOICE_KEYS,
    Edit.APPEARANCE: (*CHARACTER_KEYS, "portrait"),
    Edit.AVATAR: ("data_base64", "expected_handle", "profile"),
    Edit.FILE: ("correlation_id", "handle", "resource_id", "text"),
    Edit.DUPLICATE: ("persona_id", "name", "instance_id"),
    Edit.DELETE: ("persona_id", "correlation_id"),
}

# A write precondition, separate from the intent a review signs. Character
# operations have their own integer expected_revision in the intent itself.
PROFILE_WRITES = {Edit.PROFILE, Edit.INSTANCE, Edit.SKILLS}
EDIT_METHOD_PARAMS = {
    **{method.value: (*fields, "client_scope", "review", *(("expected_revision",) if method in PROFILE_WRITES else ()))
       for method, fields in BODIES.items()},
    "runtime.agent.edit.preview": ("subject", "client_scope", "intent", "expected_profile_revision", "copy"),
    "runtime.agent.directory": ("client_scope",),
    "runtime.persona.instance.detail": ("instance_id", "client_scope"),
    "runtime.character.assignment.get": (*SUBJECT_KEYS, "client_scope"),
}


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def require_shape(value, allowed, required=()):
    if not isinstance(value, dict) or value.keys() - set(allowed) or set(required) - value.keys():
        raise AgentEditRefused("invalid_params", -32602)


def nonblank(value, field, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or value != value.strip():
        raise AgentEditRefused("invalid_params", -32602, field=field)
    return value
