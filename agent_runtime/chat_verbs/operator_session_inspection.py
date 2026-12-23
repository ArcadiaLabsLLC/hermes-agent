"""Session inspection through the native model, history and skill authorities."""
from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.agent_readiness import persona_profile_context
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, apply_instance_model_overrides
from agent_runtime.runtime_config import AgentRuntimeConfig
from agent_runtime.chat_history import OperatorConversationRefused, inspection_identity, operator_session_read
from agent_runtime.chat_history import chat_lineage_aggregate, token_usage_fields
from agent_runtime.chat_settings import persona_chat_native_history, next_turn_model_selection
from agent_runtime.chats import persona_chat_native_tip
from agent_runtime.install_roots import resolve_persona_profile

__layer__ = "lanes"


def inspect_operator_settings(params: dict[str, Any]) -> dict[str, Any]:
    with operator_session_read(params) as (instance, session):
        config = load_agent_runtime_config()
        persona = inspection_persona(instance, config)
        tip = persona_chat_native_tip(session.db, params["session_id"])
        usage = chat_lineage_aggregate(session.db, root_session_id=params["session_id"],
                                   active_session_id=tip)
        return {
            **inspection_identity(params, session.owner),
            # The one answer the turn itself folds (RT-THE-MODEL-A-CHAT-SHOWS-IS-THE-MODEL-ITS-NEXT-REPLY-RUNS-ON):
            # a dispatched thread's inherited model shows here as it runs.
            "model": next_turn_model_selection(session_db=session.db, session_id=params["session_id"],
                                               persona=persona, config=config, instance=instance),
            "usage": token_usage_fields({**session.row, **usage}),
        }


def inspection_persona(instance: PersonaInstance, config: AgentRuntimeConfig) -> AgentPersona:
    persona = next((row for row in ensure_persisted_personas(config)
                    if row.id == instance.persona_id), None)
    if persona is None:
        raise OperatorConversationRefused("agent_unavailable")
    return persona


def inspect_operator_permissions(params: dict[str, Any]) -> dict[str, Any]:
    """Read the existing permission authority without activating a chat or consuming a grant."""
    from agent_runtime.chat_tools import permission_state_for_chat

    with operator_session_read(params) as (instance, session):
        persona = inspection_persona(instance, load_agent_runtime_config())
        binding = resolve_persona_profile(persona)
        if binding.readiness != "ready":
            raise OperatorConversationRefused("profile_unavailable")
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            facts = permission_state_for_chat(persona, session_id=params["session_id"])
        return {**inspection_identity(params, session.owner), "permission_state": facts}


def inspect_operator_skills(params: dict[str, Any]) -> dict[str, Any]:
    """The conversation's skills."""
    from agent_runtime.skills import agent_skill_pointers, skill_pointer_scope
    from agent_runtime.subagents import SKILLS_OPERATIONS

    operation = params.get("operation")
    if operation not in SKILLS_OPERATIONS:
        raise OperatorConversationRefused("invalid_skill_operation")
    with operator_session_read(params) as (instance, session):
        if operation == "history":
            data = _operator_skill_history(session.db, params["session_id"])
        else:
            persona = inspection_persona(instance, load_agent_runtime_config())
            persona = apply_instance_model_overrides(persona, instance)
            tip = persona_chat_native_tip(session.db, params["session_id"])
            current = session_record_row(session.db, tip) or session.row
            with skill_pointer_scope(agent_skill_pointers(persona.skills, instance.workspace_id)):
                data = _operator_skill_document(persona, params, cwd=current.get("cwd"))
        return {**inspection_identity(params, session.owner), **data}


def _operator_skill_document(persona: AgentPersona, params: dict[str, Any], *, cwd: str | None) -> dict[str, Any]:
    from agent.runtime_cwd import reset_session_cwd, set_session_cwd
    from agent_runtime.chat_tools import apply_chat_lane_tool_scope
    from agent_runtime.skills import skill_inspection_reader
    from agent_runtime.chat_tools import permission_options_for_chat
    from agent_runtime.chat_tools import resolve_tool_visibility
    from agent_runtime.chat_turn import mission_chat_workdir_for_persona

    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        raise OperatorConversationRefused("profile_unavailable")
    with persona_profile_context(binding, runtime_root=roots.store_root()):
        options = permission_options_for_chat(persona, session_id=params["session_id"])
        options = apply_chat_lane_tool_scope(persona, options, session_id=params["session_id"])
        visibility = resolve_tool_visibility(persona, options)
        can_load = "skill_view" in visibility["final_model_tools"]
        token = set_session_cwd(cwd or mission_chat_workdir_for_persona(persona).path)
        try:
            reader = skill_inspection_reader()
            if params["operation"] == "list":
                from agent_runtime.skills import required_preload_skill_ids

                required = set(required_preload_skill_ids(
                    list(persona.skills or []), surface="mission_chat", root_node_mode=False))
                return {"skills": [
                    {**row, "requiredEveryTurn": row["id"] in required or row["name"] in required}
                    for row in reader.catalog(can_load=can_load)
                ]}
            identifier = params.get("skill_id")
            if not isinstance(identifier, str) or not identifier or len(identifier) > 512:
                raise OperatorConversationRefused("invalid_skill_id")
            return {"skill": reader.detail(identifier, can_load=can_load)}
        finally:
            reset_session_cwd(token)


def _operator_skill_history(db: Any, session_id: str) -> dict[str, Any]:
    from agent_runtime.turn_requests import chat_may_be_busy
    from agent_runtime.skills import skill_load_history

    tip = persona_chat_native_tip(db, session_id)
    history = persona_chat_native_history(db, tip)
    return {"loaded": skill_load_history(history),
            "preloadHistoryIncluded": True,
            "historyComplete": not chat_may_be_busy(session_id)}


_MEMORY_PENDING_KEYS = ("id", "action", "summary", "origin", "created_at")


def inspect_operator_memory(params: dict[str, Any]) -> dict[str, Any]:
    """What the conversation's persona remembers, read from its own profile home.

    Read-only: no store mutation, no pending write applied or discarded. ``on_lane``
    says whether this persona's turns load that memory at all
    (``include_profile_memory``); the stores are read either way so a console can
    show what a turn would see once it is switched on."""
    with operator_session_read(params) as (instance, session):
        persona = inspection_persona(instance, load_agent_runtime_config())
        binding = resolve_persona_profile(persona)
        if binding.readiness != "ready":
            raise OperatorConversationRefused("profile_unavailable")
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            document = _memory_document()
        return {**inspection_identity(params, session.owner),
                "memory": {"on_lane": bool(persona.include_profile_memory), **document}}


def _memory_document() -> dict[str, Any]:
    from approval import write_approval
    from hermes_cli.config import cfg_get, load_config_readonly
    from tools.memory_tool import (
        ENTRY_DELIMITER, MemoryStore, get_builtin_memory_config, get_builtin_memory_store_flags)
    from utils import is_truthy_value

    # MUTATION: read it with ``load_config``, as ``load_on_disk_store`` does, and the profile gets a whole home laid out.
    config = load_config_readonly()
    limits, (memory_on, user_on) = get_builtin_memory_config(config), get_builtin_memory_store_flags(config)
    store = MemoryStore(int(limits.get("memory_char_limit", 2200)), int(limits.get("user_char_limit", 1375)),
                        memory_enabled=memory_on, user_profile_enabled=user_on)
    store.load_from_disk()
    asked = cfg_get(config, write_approval.MEMORY, write_approval.CONFIG_KEY)
    asks = isinstance(asked, (bool, str)) and is_truthy_value(asked)  # as ``write_approval_enabled`` reads it
    stores = [{"target": target, "enabled": store.target_enabled(target), "entries": list(entries),
               "char_count": len(ENTRY_DELIMITER.join(entries)),
               "char_limit": limit}
              for target, entries, limit in (("memory", store.memory_entries, store.memory_char_limit),
                                             ("user", store.user_entries, store.user_char_limit))]
    pending = [{**{key: record.get(key) for key in _MEMORY_PENDING_KEYS},
                "target": (record.get("payload") or {}).get("target")}
               for record in write_approval.list_pending(write_approval.MEMORY)]
    return {"stores": stores, "write_approval": {
        "enabled": asks, "pending": pending}}
