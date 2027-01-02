"""The keys each argv-twin method honours, for the manifest ``params`` block (owner ruling L4.22).

A ``models`` table so ``method_manifest.manifest`` can read it without importing the
``lanes`` modules that register the methods. A row lists every key the handler reads.
"""

from __future__ import annotations

from agent_runtime.realms import REALM_PARAMS

__layer__ = "models"

__all__ = [
    "CHARACTERS_METHOD_PARAMS",
    "CHAT_VERB_METHOD_PARAMS",
    "GATEWAY_ACTION_METHOD_PARAMS",
    "HEALTH_METHOD_PARAMS",
    "PERSONA_TOOLSET_METHOD_PARAMS",
    "PETS_METHOD_PARAMS",
    "PROFILES_METHOD_PARAMS",
    "REALM_METHOD_PARAMS",
    "REALM_RIGHTS_METHOD_PARAMS",
    "SKILL_MODE_METHOD_PARAMS",
    "TWIN_METHOD_PARAMS",
]

#: ``runtime.characters.*`` (``rpc_methods/characters.py``).
CHARACTERS_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.characters.cells": ("draft", "row"),
    "runtime.characters.list": (),
    "runtime.characters.recolour": ("draft", "from", "to"),
    "runtime.characters.status": ("draft",),
    "runtime.characters.thumb": ("attempt", "direction", "draft", "frame", "row", "scale", "square"),
    "runtime.characters.sprite": ("include_sheet", "slug"),
}

#: ``runtime.pets.thumb`` (``rpc_methods/pets.py``).
PETS_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.pets.thumb": ("slug", "url"),
}

#: ``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` (``rpc_methods/gateway_actions.py``),
#: the method twins of the ``harness gateway`` verbs; each key is the verb's own argparse destination.
GATEWAY_ACTION_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.gateway.attach": (),
    "runtime.gateway.stop_other": ("force", "pid", "started_at"),
    "runtime.loaded_code": (),
    "runtime.jobs.record": ("record", "recording"),
    "runtime.gateway.turn_chat": ("token",),
    "runtime.gateway.turn_token": ("origin", "session_id"),
    "runtime.gateway.devices.list": (),
    "runtime.gateway.devices.remove": ("bot_device_ids", "code_device_ids", "devices"),
    "runtime.gateway.id": (),
    "runtime.gateway.introduce": ("client_scope", "correlation", "for_device", "for_install", "for_machine", "note"),
    "runtime.gateway.peers.join": (
        "account_device_id", "correlation", "expect_fingerprint", "host", "payload", "port"),
}

#: ``runtime.profiles.avatar`` (``rpc_methods/profiles.py``), a profile's avatar bytes for a remote reader.
PROFILES_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.profiles.avatar": ("profile",),
    "runtime.profiles.faces": ("name", "profile"),
    "runtime.character.portrait": ("client_scope", "id", "kind", "persona_id"),
}

#: ``runtime.health`` (``rpc_methods/health.py``) takes none and refuses any.
HEALTH_METHOD_PARAMS: dict[str, tuple[str, ...]] = {"runtime.health": ()}

#: The chat calls of ``rpc_methods/chat_verbs.py``.
CHAT_VERB_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.persona.chat.begin": ("client_scope", "lore", "opening", "session_id", "story"),
    "runtime.persona.chat.rule.set": ("client_scope", "expected_revision", "session_id", "text"),
    "runtime.persona.chat.scene.set": ("by", "client_scope", "expected_revision", "session_id", "text"),
    "runtime.persona.chat.setup.set": ("client_scope", "expected_revision", "session_id", "setup"),
}

#: The nine ``runtime.realm.*`` twins (``rpc_methods/realm.py`` ``REALM_METHODS``): each honours exactly the keys
#: its realm request accepts (``agent_runtime.realms.REALM_PARAMS``, the one table).
REALM_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.realm." + name: REALM_PARAMS["runtime.realm." + name]
    for name in ("adopt", "agents.set", "agents.show", "sync.history", "sync.publish", "sync.pull", "sync.resolve",
                 "sync.revert", "sync.status")
}

#: ``runtime.skills.mode.set`` (``rpc_methods/skill_modes.py``) — method-lane-only, no argv twin.
SKILL_MODE_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.skills.mode.set": ("client_scope", "mode", "profile", "skill"),
}

#: ``runtime.realm.rights.*`` (``rpc_methods/realm.py``) — method-lane-only, no argv twin: no shell verb says it.
REALM_RIGHTS_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.realm.rights.get": ("realm_id",),
    "runtime.realm.rights.set": ("client_scope", "rights"),
}

#: ``runtime.realm.sync.changes`` (``rpc_methods/realm.py``) — method-lane-only, no argv twin.
REALM_CHANGES_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.realm.sync.changes": REALM_PARAMS["runtime.realm.sync.changes"],
}

#: ``runtime.persona.toolset.*`` (``rpc_methods/console_operations.py``) — method-lane-only, no argv twin.
PERSONA_TOOLSET_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    "runtime.persona.toolset.approve": ("mode", "persona_id", "reason", "toolset", "toolsets"),
    "runtime.persona.toolset.list": ("client_scope", "persona_id"),
}

#: Every twin family's rows, merged; the manifest publishes this.
TWIN_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    **CHARACTERS_METHOD_PARAMS,
    **PETS_METHOD_PARAMS,
    **GATEWAY_ACTION_METHOD_PARAMS,
    **REALM_RIGHTS_METHOD_PARAMS,
    **REALM_CHANGES_METHOD_PARAMS,
    **PROFILES_METHOD_PARAMS,
    **HEALTH_METHOD_PARAMS,
    **CHAT_VERB_METHOD_PARAMS,
    **REALM_METHOD_PARAMS,
}
