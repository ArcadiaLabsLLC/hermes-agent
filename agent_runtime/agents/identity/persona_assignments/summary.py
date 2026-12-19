"""The wire summaries of persona instances and assignments (the roster rows the
snapshot and the status lanes ship), the tool-visibility detail, and the token
sanitizers every summary field passes through.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any

from agent_runtime.install_roots import persona_instance_address_field
from agent_runtime.agents.characters.character_assignment import resolve_character_assignment
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
from agent_runtime.agents.identity.persona_assignments.identity import display_name_for_profile
from agent_runtime.agents.profiles.persona_profiles import declared_lane_toolsets, effective_toolsets
from agent_runtime.vocabulary import safe_assignment_token, skill_pointer_row
from agent_runtime.skills import skill_pointers
from agent_runtime.vocabulary import ACTIVE_LANE_STATES
from agent_runtime.chat_tools import (
    default_permission_mode,
    permission_options_for_chat,
)
from agent_runtime.chat_tools import (
    permission_state_for_persona,
    resolve_tool_visibility,
    turn_tool_context_for_persona,
)

__layer__ = "stores"

#: Reads the persona roster on demand — ``config.ensure_persisted_personas``,
#: passed by a ``stores``-or-higher caller.
PersonaRoster = Callable[[], Iterable[AgentPersona]]

__all__ = [
    "PERSONA_INSTANCE_LIST_FIELDS",
    "PERSONA_INSTANCE_VISIBILITY_FIELDS",
    "_persona_instance_is_active_lane",
    "profile_visibility_persona",
    "active_persona_instance_agent_summaries",
    "instances_in_turn",
    "persona_instance_list_row",
    "persona_instance_summary",
    "persona_instance_tool_detail",
    "persona_instance_visibility_ref",
    "instance_activity",
]


# S56 removed ``persona_instance_runtime_enabled`` and
# ``persona_assignment_store_enabled``. Both read
# ``enterprise_worker_sessions``, a config block named for a lane that no longer
# exists, and they gated the persona-instance ROSTER — the identity substrate
# every Mission Control surface keys on. The enabled shape has been the only
# shape for months (the live alice config sets all three fields true), and there
# is no disable consumer: nothing in either repo branches on a false verdict
# except the CLI's own "runtime is disabled" print. Both sections are now
# unconditional; the ``persona_instance_runtime`` WIRE block survives and
# reports the truth. See tests/agent_runtime/test_s56_config_block_removal.py (deleted 2026-09-24)
# (`::test_the_roster_section_is_emitted_unconditionally`, `:186`, and
# `::test_an_operator_config_that_still_disables_the_old_block_does_not_suppress_the_roster`,
# `:260`) -- this line named test_s56_roster_gate_removal.py, which never
# existed; repointed MCF-78 2026-08-20.


def _chat_lane_tool_options(instance: PersonaInstance, visibility_persona: AgentPersona) -> Any:
    """The instance's chat-lane permission options, scoped as the chat lane scopes them."""
    tool_options = permission_options_for_chat(
        visibility_persona,
        session_id=instance.default_chat_session_id,
        task_id=instance.current_task_id,
        goal_id=instance.goal_id,
        runtime_root=instance.runtime_root,
    )
    # T9b: this preview is the persona instance's operator CHAT lane, so it
    # must reflect the chat-lane scoping (augmentation + cost cuts + restore
    # knob + registry hygiene) — not the raw effective_toolsets. Lazy import
    # avoids a module-load cycle; the chat-lane authority stays single.
    from agent_runtime.chat_tools import apply_chat_lane_tool_scope

    apply_chat_lane_tool_scope(
        visibility_persona, tool_options, session_id=instance.default_chat_session_id
    )
    return tool_options


def _state_value(instance: PersonaInstance) -> str:
    return instance.state.value if hasattr(instance.state, "value") else str(instance.state)


def persona_instance_mission_fields(instance: PersonaInstance) -> dict[str, Any]:
    """An instance's mission keys (``state``, ``goal_id``, ``current_chat_goal``), read from the stored
    instance: the one builder the frame's summary row and ``runtime.agent.directory`` both spread, so
    the two answers cannot differ."""

    return {
        "state": _state_value(instance),
        "goal_id": instance.goal_id,
        "current_chat_goal": instance.current_chat_goal,
    }


def _model_selection(instance: PersonaInstance, visibility_persona: AgentPersona | None) -> dict[str, Any]:
    """The agent's own next-turn model answer (no chat yet: a draft), through the one resolver every chat reads."""

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.chats import next_turn_model_selection

    return next_turn_model_selection(
        session_db=None, session_id=None, persona=visibility_persona, config=load_agent_runtime_config(),
        instance=instance,
    )


#: The fields of a lean ``runtime.persona.instance.list`` row: what an agent list row shows
#: (name, state, model, portrait), the ids it keys and groups on (role and profile id included),
#: the chat it has loaded (``loaded_chat_session_id``: the one chat pointer, null when the caller's
#: account may not read that chat), the recency it sorts by, and the instance's address (absent when
#: this process has no machine identity).
PERSONA_INSTANCE_LIST_FIELDS = (
    "persona_instance_id",
    "persona_id",
    "role",
    "profile_id",
    "loaded_chat_session_id",
    "display_name",
    "state",
    "working",
    "status",
    "effective_model",
    "character_assignment",
    "workspace_id",
    "updated_at",
    "address",
)


def persona_instance_list_row(
    instance: PersonaInstance,
    persona: AgentPersona | None = None,
    *,
    in_turn: frozenset[str],
    roster: PersonaRoster | None = None,
    instance_id: str | None = None,
) -> dict[str, Any]:
    """One instance's lean list row: :data:`PERSONA_INSTANCE_LIST_FIELDS`, each the value
    :func:`persona_instance_summary` gives that key, built through the same helpers but with
    no tool-visibility or chat-lane resolution (the cost of the full row). *instance_id* is the
    id the row names the agent by (its canonical id), the record's own when absent."""

    instance_id = instance_id or instance.id
    visibility_persona = persona or profile_visibility_persona(instance, roster)
    return {
        "persona_instance_id": instance_id,
        "persona_id": instance.persona_id,
        "role": instance.role,
        "profile_id": getattr(visibility_persona, "hermes_profile", None),
        "loaded_chat_session_id": instance.default_chat_session_id,
        "display_name": instance.display_name,
        **instance_activity(instance, in_turn, instance_id=instance_id),
        # MUTATION: read ``instance.model`` here and test_an_instance_list_row_is_the_frames_row_for_that_id
        # reddens (an inheriting agent's row names no model).
        "effective_model": _model_selection(instance, visibility_persona)["effective_model"],
        "character_assignment": resolve_character_assignment(instance, visibility_persona),
        "workspace_id": instance.workspace_id,
        "updated_at": instance.updated_at,
        # MUTATION: drop this and test_every_agent_list_and_detail_row_carries_its_address reddens.
        **persona_instance_address_field(instance_id),
    }


def persona_instance_summary(
    instance: PersonaInstance,
    persona: AgentPersona | None = None,
    *,
    roster: PersonaRoster | None = None,
    instance_id: str | None = None,
) -> dict[str, Any]:
    """One persona instance's wire row (``persona list``, the snapshot roster, ``status``).

    *instance_id* is the id the row names the agent by (the detail call's canonical id), the
    record's own when absent.

    Reads no profile readiness: the row carries only the tool-visibility head
    scalars, none of which depends on it (w3-perf; it was computed per row and
    discarded — credential pools and plugin discovery per profile home).
    """
    instance_id = instance_id or instance.id
    visibility_persona = persona or profile_visibility_persona(instance, roster)
    profile_id = getattr(visibility_persona, "hermes_profile", None)
    # Each skill as its pointer row ({pointer, skill, source}); a stored bare name is no pointer and drops out.
    skills = [skill_pointer_row(pointer) for pointer in skill_pointers(
        instance.skill_overrides
        if instance.skill_overrides is not None
        else getattr(visibility_persona, "skills", None)
    )]
    tool_options = (
        _chat_lane_tool_options(instance, visibility_persona)
        if visibility_persona is not None
        else None
    )
    model_selection = _model_selection(instance, visibility_persona)
    summary = {
        "character_assignment": resolve_character_assignment(instance, visibility_persona),
        "agent_profile_id": instance_id,
        "agent_profile_display_name": instance.display_name,
        "source_persona_id": instance.persona_id,
        "source_profile_id": profile_id,
        "persona_instance_id": instance_id,
        "persona_id": instance.persona_id,
        "role": instance.role,
        "display_name": instance.display_name,
        "profile_id": profile_id,
        "backing_profile": profile_id,
        "repo_scope_label": getattr(persona, "repo_scope_label", None),
        "skills": skills,
        "skill_overrides": (
            [skill_pointer_row(pointer) for pointer in skill_pointers(instance.skill_overrides)]
            if instance.skill_overrides is not None else None
        ),
        # Instance model-override tier (None = inherit persona live). The
        # effective_* pair is the agent-level value (override or persona
        # default); the config-default tier below persona resolves at runtime.
        "model": instance.model,
        "provider": instance.provider,
        "api_mode": instance.api_mode,
        "model_is_override": bool(instance.model or instance.provider or instance.reasoning_effort),
        "effective_model": model_selection["effective_model"],
        "effective_provider": model_selection["effective_provider"],
        # Per-instance reasoning-effort override (None = inherit runtime default)
        # The legacy boolean remains a projection of the structured provider
        # capabilities; unknown options never become a guessed four-level dial.
        "reasoning_effort": instance.reasoning_effort,
        "reasoning_supported": (model_selection["reasoning_capabilities"]["state"] == "supported"
                                and bool(model_selection["reasoning_capabilities"]["levels"])),
        "reasoning_capabilities": model_selection["reasoning_capabilities"],
        # The DECLARED lane toolsets (S0a A2), not the persona's legacy field:
        # the field is read by no admission path since A1, so projecting it here
        # made the launcher's instance summary describe a capability set no turn
        # ever ran with. (The legacy field itself was deleted 2026-10-08.)
        "toolsets": effective_toolsets(visibility_persona)
        if visibility_persona is not None
        else [],
        "toolset_declaration": declared_lane_toolsets(visibility_persona).row()
        if visibility_persona is not None
        else None,
        "runtime_root": instance.runtime_root,
        **persona_instance_mission_fields(instance),
        "lifecycle_mode": instance.mode,
        "mode": instance.mode,
        "workspace_id": instance.workspace_id,
        "realm_id": instance.realm_id,
        "steered_by": list(instance.steered_by),
        "returned_to": instance.returned_to,
        # S70 removed the two duplicate ALIASES this row used to carry
        # (contract 54): ``current_work_assignment_id`` and ``attached_task_id``
        # projected byte-identical values to the canonical keys below them, so a
        # reader could never distinguish them. No Launcher code read either name;
        # the only reader was the orphan classifier's own alias slot, which reads
        # the canonical key in the same predicate. Note the asymmetry the ledger
        # missed: ``attached_task_id`` was NOT writer-less — ``current_task_id``
        # is written live by the steer/goal-id lane — it was merely redundant.
        "current_assignment_id": instance.current_assignment_id,
        # RT-TASK-BOUND-WIRE-PRUNE removed ``current_task_id``: stored-only and always
        # null on a live row since RT-TASK-BOUND-MISSION-LANES, and the launcher decodes
        # it no more (MC-TASK-BOUND-WIRE-READERS).
        # S56 removed ``active_worker_session_id`` from this row (contract 47).
        # Its only writer was ``update_from_worker``, which went with the worker
        # session store; the field could never be non-null again.
        "active_run_id": instance.active_run_id,
        "default_chat_session_id": instance.default_chat_session_id,
        "chat_session_id": instance.default_chat_session_id,
        "session_id": instance.default_chat_session_id,
        # S70 (contract 54) also dropped ``context_receipt_id`` /
        # ``compression_receipt_id`` / ``tool_budget_used`` /
        # ``watchdog_warning_count`` from this row: writer-less since the
        # worker/goal lanes died AND with no consumer past the Launcher's model
        # copy. ``token_budget_used`` / ``last_heartbeat_at`` are just as
        # writer-less but STAY — both are read live downstream (token-total
        # fallback; roster recency, gateway state frame, orphan heartbeat hold),
        # so they are a reader-side retirement, not a wire cleanup.
        "skill_manifest_hash": instance.skill_manifest_hash,
        "token_budget_used": instance.token_budget_used,
        "last_heartbeat_at": instance.last_heartbeat_at,
        "updated_at": instance.updated_at,
    }
    if visibility_persona is not None:
        # Residue-slim R2: the heavy tool-detail payloads
        # (``turn_tool_context`` / ``tool_resolution`` / ``permission_state`` /
        # ``blocked_tools`` — ~97% of this row's bytes) leave the wire row behind
        # a typed ``visibility_ref`` pointer and are rebuilt on demand by
        # ``harness persona-instance detail <id> --json``. ``agent_hud_state`` is
        # RETIRED outright (the situational-HUD lane in ``runtime_hud.py`` is the
        # single HUD authority now). The always-visible agents drawer renders only
        # the head SCALARS below, derived at emit from the same tool-visibility
        # resolution (never from the retired hud state).
        tool_resolution = resolve_tool_visibility(
            visibility_persona,
            tool_options,
            include_readiness=False,
        )
        # Fallback follows the RUNTIME DEFAULT (see snapshot._agent_summary).
        summary["permission_mode"] = tool_resolution.get("permission_mode") or default_permission_mode()
        summary["mutation_boundary"] = tool_resolution["mutation_boundary"]
        summary["tool_count"] = tool_resolution["final_tool_count"]
        summary["blocked_tools_count"] = len(tool_resolution["blocked_tools"])
        summary["effective_toolsets"] = tool_resolution["effective_toolsets"]
        summary["visibility_ref"] = persona_instance_visibility_ref(instance_id)
    # MUTATION: build this from ``instance.id`` and test_a_rekeyed_agent_is_named_by_its_canonical_id_in_every_call
    # reddens (the detail's address names the alias).
    summary.update(persona_instance_address_field(instance_id))
    return summary


#: The tool-detail fields R2 evicts from ``persona_instance_summary`` /
#: ``_agent_summary`` and serves on demand. ``agent_hud_state`` is deliberately
#: absent — retired, not evicted.
PERSONA_INSTANCE_VISIBILITY_FIELDS = (
    "tool_resolution",
    "turn_tool_context",
    "permission_state",
    "blocked_tools",
)


def persona_instance_visibility_ref(entity_id: str) -> dict[str, Any]:
    """Typed pointer replacing the evicted tool-detail payloads on a wire row.

    Mirrors the S8 ``detail_ref`` grammar (``evicted`` / id / evicted ``fields`` /
    ``fetch`` verb). The launcher renders an honest fetch affordance and pulls the
    full payloads via the fetch verb when the visibility dialog opens. Shared by
    ``persona_instance_summary`` and ``_agent_summary`` — both evict the same four
    fields and both fetch through ``harness persona-instance detail`` (which
    resolves a persona-instance id OR a persona id)."""

    return {
        "evicted": True,
        "id": entity_id,
        "fields": list(PERSONA_INSTANCE_VISIBILITY_FIELDS),
        "fetch": "harness persona-instance detail <id> --json",
    }


def persona_instance_tool_detail(
    instance: PersonaInstance,
    persona: AgentPersona | None = None,
    *,
    roster: PersonaRoster | None = None,
    instance_id: str | None = None,
) -> dict[str, Any] | None:
    """The evicted tool-detail payloads for one persona instance, rebuilt from the
    same tool-visibility resolution ``persona_instance_summary`` used before R2.

    Served by ``harness persona-instance detail`` — the on-demand fetch behind the
    ``visibility_ref`` pointer. Returns ``None`` when no backing persona resolves
    (an honest "unavailable" the launcher surfaces, never a fake-empty payload).
    ``agent_hud_state`` is intentionally NOT rebuilt here (retired)."""

    visibility_persona = persona or profile_visibility_persona(instance, roster)
    if visibility_persona is None:
        return None
    tool_options = permission_options_for_chat(
        visibility_persona,
        session_id=instance.default_chat_session_id,
        task_id=instance.current_task_id,
        goal_id=instance.goal_id,
        runtime_root=instance.runtime_root,
    )
    # T9b: this on-demand tool detail is the persona instance's operator CHAT
    # lane — scope the preview to it (see apply_chat_lane_tool_scope).
    from agent_runtime.chat_tools import apply_chat_lane_tool_scope

    apply_chat_lane_tool_scope(
        visibility_persona, tool_options, session_id=instance.default_chat_session_id
    )
    tool_resolution = resolve_tool_visibility(visibility_persona, tool_options)
    return {
        "persona_instance_id": instance_id or instance.id,
        "persona_id": instance.persona_id,
        "display_name": instance.display_name,
        "tool_resolution": tool_resolution,
        "turn_tool_context": turn_tool_context_for_persona(
            visibility_persona, tool_options, visibility=tool_resolution
        ),
        "permission_state": permission_state_for_persona(
            visibility_persona, tool_options, visibility=tool_resolution
        ),
        "blocked_tools": tool_resolution["blocked_tools"],
    }


def active_persona_instance_agent_summaries(
    instances: list[PersonaInstance],
    personas_by_id: dict[str, AgentPersona] | None = None,
    *,
    roster: PersonaRoster | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    personas_by_id = personas_by_id or {}
    for instance in instances:
        instance_id = safe_assignment_token(getattr(instance, "id", None))
        if not instance_id or instance_id in seen:
            continue
        if not _persona_instance_is_active_lane(instance):
            continue
        persona_id = safe_assignment_token(getattr(instance, "persona_id", None)) or instance_id
        row = persona_instance_summary(
            instance,
            personas_by_id.get(persona_id),
            roster=roster,
        )
        row["runtime_agent_kind"] = "persona_instance"
        row["source_persona_id"] = persona_id
        row["persona_id"] = instance_id
        row["agent_profile_id"] = instance_id
        row["persona_instance_id"] = instance_id
        row["base_persona_id"] = persona_id
        row["display_name"] = row.get("display_name") or instance_id
        seen.add(instance_id)
        rows.append(row)
    return rows


def _persona_instance_is_active_lane(instance: PersonaInstance) -> bool:
    state = getattr(instance, "state", None)
    state_text = state.value if hasattr(state, "value") else str(state or "")
    if state_text in ACTIVE_LANE_STATES:
        return True
    return any(
        bool(getattr(instance, attr, None))
        for attr in ("current_task_id", "goal_id", "current_assignment_id", "active_run_id")
    )


def instances_in_turn() -> frozenset[str]:
    """The agents with a chat turn in flight now: one turn-journal walk, whatever the number of agents."""

    from agent_runtime.chat_turn import inflight_turn_rows

    return frozenset(str(row.get("persona_instance_id") or "") for row in inflight_turn_rows()) - {""}


def instance_activity(instance: PersonaInstance, in_turn: frozenset[str], *,
                      instance_id: str) -> dict[str, Any]:
    """Hermes' one verdict on whether an agent is working: an active lane (its state, or a task, goal,
    assignment or run it holds) or a chat turn of its in flight (*in_turn*, :func:`instances_in_turn`)."""

    state = _state_value(instance)
    working = _persona_instance_is_active_lane(instance) or instance_id in in_turn or instance.id in in_turn
    if working:
        status = "blocked" if state in {"blocked", "waiting_on_human"} else "running"
    elif state in {"closed", "completed"}:
        status = "completed"
    elif state in {"cancelled", "failed"}:
        status = "failed"
    else:
        status = "idle" if state in {"idle", "blocked"} else "unknown"
    return {"state": state, "working": working, "status": status}


def profile_visibility_persona(
    instance: PersonaInstance, roster: PersonaRoster | None
) -> AgentPersona | None:
    """The persona an instance is shown as when the caller passed none.

    Its own persona (the one ``instance.persona_id`` names) when ``roster`` (the
    ``stores`` caller's ``config.ensure_persisted_personas``) holds it: an
    instance's profile is its persona's. A ``profile_<name>`` channel with no
    persona row is shown as the configured persona binding ``<name>``, else a
    standin built from the instance. ``roster=None`` is the standin by
    construction: this module is ``policy`` and never reads the store itself,
    so a caller that wants the configured persona passes the roster.
    """

    persona_id = (instance.persona_id or "").strip()
    try:
        persisted_personas = list(roster()) if roster is not None else []
    except Exception:
        persisted_personas = []
    own = next(
        (
            candidate
            for candidate in persisted_personas
            if persona_id and safe_assignment_token(getattr(candidate, "id", None)) == safe_assignment_token(persona_id)
        ),
        None,
    )
    if own is None and not persona_id.lower().startswith("profile_"):
        return None
    profile_id = (
        str(getattr(own, "hermes_profile", None) or "").strip()
        if own is not None
        else persona_id[len("profile_"):].strip()
    )
    resolved_persona_id = persona_id or (f"profile_{profile_id}" if profile_id else "profile_unknown")
    display_name = instance.display_name or display_name_for_profile(profile_id or resolved_persona_id)
    configured = own or next(
        (
            candidate
            for candidate in persisted_personas
            if profile_id
            and safe_assignment_token(getattr(candidate, "hermes_profile", None))
            == safe_assignment_token(profile_id)
        ),
        None,
    )
    if configured is not None:
        return replace(
            configured,
            id=resolved_persona_id,
            display_name=display_name,
            hermes_profile=profile_id or configured.hermes_profile,
            skills=(
                list(instance.skill_overrides)
                if instance.skill_overrides is not None
                else list(configured.skills)
            ),
        )
    return AgentPersona(
        id=resolved_persona_id,
        display_name=display_name,
        role=instance.role,
        model=instance.model,
        provider=instance.provider,
        api_mode=instance.api_mode,
        system_prompt_path="",
        hermes_profile=profile_id or None,
        skills=list(instance.skill_overrides or []),
    )
