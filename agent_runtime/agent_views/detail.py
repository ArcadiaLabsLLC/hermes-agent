"""``runtime.persona.instance.detail``: one agent's detail, read when it is opened.

The detail behind a lean list row (owner 2026-12-03: a list call "should return just the
instance ids with a quick reminder of an instances properties to pull if need be"): the
frame's full ``persona_instances`` row (``persona_instance``) with whose account pays its turns (``provider_account``), the tool-detail payloads R2
evicted from it (``visibility_ref``), the directory fields and the agent's safe settings.
Also served by ``harness persona-instance detail``.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from agent_runtime.agent_views.roster import runtime_personas_by_id
from agent_runtime.agent_views.summary import instance_activity, persona_instance_summary, persona_instance_tool_detail
from agent_runtime.agent_views.template_listing import persona_readiness
from agent_runtime.agent_views.template_rows import profile_card_fields
from agent_runtime.agents import (
    AgentStore, PersonaInstanceStore, agents_in_turn, directory_fields, instance_for_id, is_runtime_persona,
    target_for, unreachable_reason)
from agent_runtime.agent_actions import Subject, action_inventory, project_agent_read
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.agent_readiness import profile_readiness_for_visibility
from agent_runtime.chat_tools import preview_tool_surface, resolve_tool_visibility

__layer__ = "lanes"

__all__ = [
    "ChatUnavailable",
    "agent_tool_detail",
    "persona_instance_detail_for_id",
]


class ChatUnavailable(LookupError):
    """The chat asked for is not there, not this agent's or not the reader's to read; nobody is told which."""


def agent_tool_detail(agent: Any) -> dict[str, Any]:
    """The evicted tool-detail payloads for one persona (``agents`` section row),
    rebuilt read-only — the same fields ``_agent_summary`` carried before R2 evicted
    them (minus the retired ``agent_hud_state``)."""

    from agent_runtime.chat_tools import permission_state_for_persona, turn_tool_context_for_persona

    tool_resolution = resolve_tool_visibility(agent, profile_readiness=profile_readiness_for_visibility(agent))
    return {
        "persona_id": agent.id,
        "display_name": agent.display_name,
        "tool_resolution": tool_resolution,
        "turn_tool_context": turn_tool_context_for_persona(
            agent, visibility=tool_resolution,
            tool_surface=preview_tool_surface(agent, None, tool_resolution["permission_mode"], tool_resolution)),
        "permission_state": permission_state_for_persona(agent, visibility=tool_resolution),
        "blocked_tools": tool_resolution["blocked_tools"],
    }


def _with_its_settings(persona: Any, summary: Any) -> dict[str, Any]:
    """The row with ``provider_account``, whose account pays a turn, and ``default_level``, how much the agent may do in a
    chat that chose nothing (as ``chat_verbs.chat_level`` names it); for the detail only, as it reads the agent's files."""
    from agent_runtime.agent_readiness import persona_profile_context
    from agent_runtime.chat_tools import approval_policy_mode, default_permission_mode
    from agent_runtime.install_roots import resolve_persona_profile, roots
    from agent_runtime.providers import answering_account
    from agent_runtime.vocabulary import level_name

    row = {**to_jsonable(summary), "provider_account": None, "default_level": None}
    if persona is None or (binding := resolve_persona_profile(persona)).readiness != "ready":
        return row
    with persona_profile_context(binding, runtime_root=roots.store_root()):
        if provider := row.get("effective_provider"):
            row["provider_account"] = answering_account(provider)
        return {**row, "default_level": level_name(default_permission_mode(), approval_policy_mode())}


def _root_of_its_chat(session_id: str, instance_id: str, instances: Any, reader: Any) -> str:
    """The first session of the chat ``session_id``, which what was set for the chat is kept under."""
    from agent_runtime.chats import ChatNotFound, chat_agent, open_chat

    try:
        # MUTATION: skip either check and test_two_chats_of_one_agent_each_show_their_own_tools reads another's chat.
        holder = instance_for_id(chat_agent(session_id) or "", instances) if reader.admits(session_id) else None
        if holder is None or holder[0] != instance_id:
            raise ChatUnavailable(session_id)
        with open_chat(session_id) as (chat, _reader):
            return str(chat.root["id"])
    except ChatNotFound as exc:
        raise ChatUnavailable(session_id) from exc


def persona_instance_detail_for_id(entity_id: str, *, session_id: str | None = None, reader: Any = None,
                                   client_scope: str | None = None, authority=None, skill_resolver=None) -> dict[str, Any] | None:
    """One agent's detail, rebuilt read-only.

    Resolves ``entity_id`` as an agent's canonical id or an alias of it first
    (``identity_lookup.instance_for_id``; the answer names the canonical id), then falls back to a
    persona (agent) id — both wire rows carry a ``visibility_ref`` pointing here. An
    instance answer carries ``persona_instance``: the frame's full row for it (``None``
    for a stored instance the roster does not offer). Read-only (lists stores, mutates
    nothing). Returns ``None`` on a genuine miss (an honest ``not_found`` the launcher
    surfaces as 'unavailable', never a fabricated empty payload).

    ``session_id``: the tool fields are of that chat of the agent, and name it as it was asked for, where they are
    else of its default chat; ``reader`` may read it, or :class:`ChatUnavailable` is raised.

    A persona-backed answer carries ``settings``, the agent's safe settings
    (``agent_settings_summary``): never its ``config.yaml``, which no verb serves."""

    token = str(entity_id or "").strip()
    if not token:
        return None
    from agent_runtime.agent_views.agent_settings_summary import agent_settings_summary
    from agent_runtime.agents import ensure_persisted_personas, persona_profiles

    agents = AgentStore().list_all()
    personas_by_id = runtime_personas_by_id(agents)
    scan = PersonaInstanceStore().scan_all()
    found = instance_for_id(token, scan.instances)
    if found is not None:
        # MUTATION: match the stored ``instance.id == token`` here and
        # test_a_rekeyed_agent_is_named_by_its_canonical_id_in_every_call reddens (asked by an alias, it answers by the alias).
        instance_id, instance = found
        from agent_runtime.chats import readable_chat_ids

        # MUTATION: retain the foreign root and test_scoped_open_enforces_the_offer_and_redacts_hidden_counts
        # reddens even if all three session aliases are redacted. Tool context also names its session.
        root = instance.default_chat_session_id
        if root and root not in readable_chat_ids([root], client_scope=client_scope):
            instance = replace(instance, default_chat_session_id=None, current_chat_goal=None, goal_id=None)
        persona = personas_by_id.get(str(getattr(instance, "persona_id", "") or ""))
        opened = instance
        if session_id:
            root = _root_of_its_chat(session_id, instance_id, scan.instances, reader)
            opened = replace(instance, default_chat_session_id=root,
                             goal_id=instance.goal_id if root == instance.default_chat_session_id else None)
        detail = persona_instance_tool_detail(opened, persona, surface_of=preview_tool_surface,
                                              roster=ensure_persisted_personas, instance_id=instance_id)
        if detail is None:
            return None
        if session_id:
            for field in ("tool_resolution", "turn_tool_context", "permission_state"):
                detail[field]["session_id"] = session_id
        settings = {} if persona is None else {"settings": agent_settings_summary(persona, instance)}
        summary = None
        if unreachable_reason(instance, persona_profiles()) is None:
            summary = _with_its_settings(persona, persona_instance_summary(
                instance, persona, roster=ensure_persisted_personas, instance_id=instance_id))
        result = {**detail, **directory_fields(persona, (instance,)), **settings, "persona_instance": summary,
                  **instance_activity(instance, agents_in_turn((instance,)), instance_id=instance_id)}
    else:
        persona = personas_by_id.get(token)
        if persona is None:
            return None
        if session_id:  # an agent's template has no chat
            raise ChatUnavailable(session_id)
        instance = None
        result = {**agent_tool_detail(persona), **directory_fields(persona, scan.instances),
                  "settings": agent_settings_summary(persona)}
    index = action_inventory(authority, client_scope, scan)
    if persona is not None and is_runtime_persona(persona):
        runtime = [agent for agent in agents if is_runtime_persona(agent)]
        _, readiness = persona_readiness(runtime, skill_resolver=skill_resolver, only_persona_id=persona.id)
        result.update(profile_card_fields(persona, readiness[persona.id]))
    if persona is not None and index and index.installation:
        # Fingerprint the records that supplied the skills, never a newer reread.
        def revision(record):
            target = target_for(persona, record, installation=index.installation)
            subject = Subject(persona, record, target)
            facts = index.facts(persona, record, kind=subject.kind)
            return subject.profile(authority, client_scope, facts=facts)["revision"]

        result["revision"] = revision(None)
        if instance is not None:
            result["instance_revision"] = revision(instance)
    return project_agent_read(result, index, client_scope)
