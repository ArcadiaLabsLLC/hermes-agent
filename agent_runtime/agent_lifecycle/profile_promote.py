"""Makes an agent out of a raw Hermes profile: its own record, bound to that profile."""

from __future__ import annotations

from dataclasses import replace

from agent_runtime.vocabulary import PROFILE_ROLE_SENTINEL, AgentPersona, AutonomyLevel

__layer__ = "stores"


def promote_profile_to_persona(
    profile_name: str,
    *,
    slot_role: str,
    personas: dict[str, AgentPersona] | None = None,
    agent_store=None,
) -> AgentPersona:
    """Mint and persist a persona that wraps the raw Hermes profile ``profile_name``.

    A profile is only a *template* — it carries no persona record — so promotion
    persists that record and points ``hermes_profile`` at the profile. When a
    matching persisted persona exists its settings are cloned; otherwise the
    supplied role remains data. Either way the agent's model is the profile's own.

    Stores are imported lazily: ``agent_runtime.runtime_config`` imports this module, so a
    top-level import would close a cycle.
    """

    from agent_runtime.agents import AgentStore

    store = agent_store if agent_store is not None else AgentStore()
    known = dict(personas or {})
    explicit_single_template = (
        next(iter(personas.values())) if personas is not None and len(personas) == 1 else None
    )
    if not known:
        try:
            for persona in store.list_all():
                known[persona.id] = persona
        except Exception:
            pass
        from agent_runtime.runtime_config import load_agent_runtime_config
        from agent_runtime.agents import ensure_persisted_personas

        for persona in ensure_persisted_personas(load_agent_runtime_config()):
            known.setdefault(persona.id, persona)
    template = next(
        (
            persona
            for persona in known.values()
            if str(getattr(persona, "role", "") or "").strip() == str(slot_role or "").strip()
        ),
        None,
    ) or known.get(str(slot_role or "").strip()) or explicit_single_template
    new_id = profile_name if profile_name not in known else f"{profile_name}_{slot_role}"
    if template is not None:
        persona = replace(
            template,
            id=new_id,
            display_name=f"{profile_name} ({slot_role})",
            hermes_profile=profile_name,
            skills=list(template.skills),
            required_mcp_servers=list(template.required_mcp_servers),
            readiness={},
        )
    else:
        role = str(slot_role or "").strip() or PROFILE_ROLE_SENTINEL
        # No model: the minted persona runs on its bound profile's own ``model:`` block.
        persona = AgentPersona(
            id=new_id,
            display_name=f"{profile_name} ({role})",
            role=role,
            # No ``toolsets=``: the minted persona's capability is its bound
            # profile's own ``toolsets:`` (``declared_lane_toolsets``).
            autonomy=AutonomyLevel.PROPOSE_ONLY.value,
            hermes_profile=profile_name,
            include_profile_memory=True,
        )
    saved = store.save(persona)
    # The owner-ruled seed keys (2026-10-03: hermes seeds them on persona create).
    from agent_runtime.agents import persona_profile_homes, seed_persona_profile

    for home in persona_profile_homes([saved]):
        seed_persona_profile(home)
    return saved

