"""The keys each argv-twin method honours, for the manifest ``params`` block (owner ruling L4.22).

A ``models`` table so ``registry.manifest`` can read it without importing the
``lanes`` modules that register the methods. A row lists every key the handler reads.
"""

from __future__ import annotations

__layer__ = "models"

__all__ = [
    "CHARACTERS_METHOD_PARAMS",
    "CHAT_VERB_METHOD_PARAMS",
    "COURSE_METHOD_PARAMS",
    "GATEWAY_ACTION_METHOD_PARAMS",
    "HEALTH_METHOD_PARAMS",
    "PERSONA_TOOLSET_METHOD_PARAMS",
    "PETS_METHOD_PARAMS",
    "PROFILES_METHOD_PARAMS",
    "REALM_METHOD_PARAMS",
    "SKILLS_PENDING_METHOD_PARAMS",
    "SKILL_CHANGES_METHOD_PARAMS",
    "TWIN_METHOD_PARAMS",
]

#: ``runtime.characters.*`` (``serve_rpc/characters.py``).
CHARACTERS_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.characters.cells": ("draft", "row"),
    "runtime.characters.list": (),
    "runtime.characters.recolour": ("draft", "from", "to"),
    "runtime.characters.status": ("draft",),
    "runtime.characters.thumb": ("attempt", "direction", "draft", "frame", "row", "scale", "square"),
    "runtime.characters.sprite": ("include_sheet", "slug"),
}

#: ``runtime.pets.thumb`` (``serve_rpc/pets.py``), the method twin of ``harness pets thumb``.
PETS_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.pets.gallery": ("limit", "local_only", "query"),
    "runtime.pets.install": ("force", "slug"),
    "runtime.pets.sprite": ("include_sheet", "slug"),
    "runtime.pets.thumb": ("slug", "url"),
}

#: ``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` / ``.peers.revoke`` (``serve_rpc/gateway_actions.py``),
#: the method twins of the ``harness gateway`` verbs; each key is the verb's own argparse destination.
GATEWAY_ACTION_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.gateway.devices.list": (),
    "runtime.gateway.id": (),
    "runtime.gateway.introduce": ("client_scope", "correlation", "for_device", "for_install", "for_machine", "note"),
    "runtime.gateway.peers.join": ("correlation", "expect_fingerprint", "host", "payload", "port"),
    "runtime.gateway.peers.revoke": ("peer_install_id",),
}

#: ``runtime.profiles.avatar`` (``serve_rpc/profiles.py``), a profile's avatar bytes for a remote reader.
PROFILES_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.profiles.avatar": ("profile",),
    "runtime.character.portrait": ("client_scope", "id", "kind", "persona_id"),
}

#: ``runtime.health`` (``serve_rpc/health.py``) takes none and refuses any.
HEALTH_METHOD_PARAMS: dict[str, tuple[str, ...]] = {"runtime.health": ()}

#: The eight chat-family twins (``serve_rpc/chat_verbs.py``); ``requested_by`` is
#: read by ``chat_verbs.door.caller_requester`` before the transport's device.
CHAT_VERB_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    # Method-lane only (no argv twin); listed here so the manifest publishes the keys it reads.
    "runtime.chat.clarify.dismiss": ("clarify_token", "client_scope", "session_id"),
    "runtime.chat.queue_skill": ("client_scope", "persona_id", "persona_instance_id", "session_id", "skill", "skills"),
    "runtime.chat.turn_audit": ("client_scope", "limit", "persona_instance_id", "session_id", "turn_id"),
    # turn_id is an optional assertion. The sender's client_message_id selects the turn.
    "runtime.chat.turn.resolve": (
        "action", "client_message_id", "client_scope", "persona_instance_id", "reason", "session_id", "turn_id"),
    "runtime.persona.chat.archive": ("client_scope", "persona_id", "persona_instance_id", "requested_by", "session_id"),
    "runtime.persona.chat.delete": ("client_scope", "persona_id", "persona_instance_id", "requested_by", "session_id"),
    "runtime.persona.chat.history": ("before", "client_scope", "limit", "session_id"),
    "runtime.persona.chat.queue": ("client_scope", "session_id"),
    "runtime.persona.chat.rename": ("client_scope", "persona_id", "persona_instance_id", "session_id", "title"),
    "runtime.persona.chat.rule.set": ("client_scope", "expected_revision", "session_id", "text"),
    "runtime.persona.chat.unarchive": ("client_scope", "persona_id", "persona_instance_id", "requested_by", "session_id"),
    # ``add_instance`` / ``independent_agent`` are refused ``placing_door_moved``, not honoured
    # (RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT); their seat params went with them.
    "runtime.persona.instance.create": (
        "client_message_id", "client_scope", "display_name", "persona_id", "requested_by", "session_id", "title"),
}

#: The eight ``runtime.realm.*`` twins (``serve_rpc/realm.py`` ``REALM_METHODS``).
REALM_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.realm.adopt": ("credential", "dry_run", "install_id", "server_id", "sort"),
    "runtime.realm.agents.set": ("agents", "credential", "dry_run", "expected_binding", "expected_selection_revision", "install_id", "none", "realm_id", "workspace", "workspace_id"),
    "runtime.realm.agents.show": ("credential", "expected_binding", "install_id", "realm_id", "workspace_id"),
    "runtime.realm.sync.history": ("cursor", "expected_binding", "install_id", "limit", "realm_id", "workspace_id"),
    "runtime.realm.sync.publish": ("credential", "dry_run", "expected_binding", "expected_sync_revision", "install_id", "realm_id", "workspace_id", "yes"),
    "runtime.realm.sync.pull": ("credential", "dry_run", "expected_binding", "expected_sync_revision", "install_id", "realm_id", "workspace_id"),
    "runtime.realm.sync.resolve": ("dry_run", "expected_binding", "expected_hold_revision", "family", "install_id", "key", "realm_id", "take", "workspace_id", "yes"),
    "runtime.realm.sync.revert": ("all", "dry_run", "expected_binding", "expected_sync_revision", "install_id", "items", "realm_id", "to", "workspace_id", "yes"),
    "runtime.realm.sync.status": ("credential", "expected_binding", "install_id", "realm_id", "workspace_id"),
}

#: ``runtime.skills.pending.*`` (``serve_rpc/skills_pending.py``), twins of
#: ``harness skills pending list|approve|reject``.
SKILLS_PENDING_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.skills.pending.approve": ("client_scope", "id", "profile"),
    "runtime.skills.pending.list": ("client_scope", "profile"),
    "runtime.skills.pending.reject": ("client_scope", "id", "profile"),
}

#: ``runtime.course.*`` (``serve_rpc/course.py``) — method-lane-only, no argv twin; listed
#: here because this is the ``models`` table the manifest reads without importing a lane.
COURSE_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.course.checkout": ("credential",),
    "runtime.course.commit": ("branch", "credential", "deletes", "files", "message", "persona_id", "persona_name"),
    "runtime.course.pull_request": ("body", "branch", "credential", "persona_id", "title"),
}

#: ``runtime.skills.changes.list`` (``serve_rpc/skills_pending.py``) — method-lane-only, no argv twin.
SKILL_CHANGES_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.skills.changes.list": ("client_scope", "chat_session_id", "limit", "profile", "skill", "turn_id"),
}

#: ``runtime.persona.toolset.*`` (``serve_rpc/console_operations.py``) — method-lane-only, no argv twin.
PERSONA_TOOLSET_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.persona.toolset.approve": ("mode", "persona_id", "reason", "toolset"),
    "runtime.persona.toolset.list": ("persona_id",),
}

#: Every twin family's rows, merged; the manifest publishes this.
TWIN_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    **CHARACTERS_METHOD_PARAMS,
    **PETS_METHOD_PARAMS,
    **GATEWAY_ACTION_METHOD_PARAMS,
    **PROFILES_METHOD_PARAMS,
    **HEALTH_METHOD_PARAMS,
    **CHAT_VERB_METHOD_PARAMS,
    **REALM_METHOD_PARAMS,
    **SKILLS_PENDING_METHOD_PARAMS,
}
