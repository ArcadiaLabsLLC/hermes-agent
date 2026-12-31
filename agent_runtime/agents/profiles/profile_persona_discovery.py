"""The named Hermes profiles no agent runs on, each as the agent it would be.

A read: a profile becomes an agent only when a person picks it as a new agent's source
(``agent_lifecycle.perform.AgentFromProfile``), never by being found (owner 2026-12-31).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from agent_runtime.vocabulary import PROFILE_PERSONA_PREFIX, PROFILE_ROLE_SENTINEL, AgentPersona, AutonomyLevel

__layer__ = "stores"

if TYPE_CHECKING:
    from agent_runtime.runtime_config import AgentRuntimeConfig

__all__ = ["unowned_profile_agents"]


def unowned_profile_agents(cfg: AgentRuntimeConfig | None = None) -> list[AgentPersona]:
    """One unsaved ``profile_<name>`` agent per live, set-up profile that no agent, stored, declared or shipped, runs on."""

    from agent_runtime.agents.catalog import SHIPPED_AGENTS
    from agent_runtime.agents.identity.persona_lifecycle import independent_profile_persona_id
    from agent_runtime.agents.identity.roster import ensure_persisted_personas
    from agent_runtime.install_roots import available_profile_template_summaries

    roster = ensure_persisted_personas(cfg)
    ids = {persona.id for persona in roster}
    owned = {str(persona.hermes_profile).strip() for persona in roster if persona.hermes_profile}
    # A shipped agent owns its profile before ``init`` places it (owner 2026-12-22).
    owned.update(agent.definition["hermes_profile"] for agent in SHIPPED_AGENTS)
    return [
        _agent_of(profile.name) for profile in available_profile_template_summaries()
        if profile.name not in owned and f"{PROFILE_PERSONA_PREFIX}{profile.name}" not in ids
        and not independent_profile_persona_id(profile.name)
    ]


def _agent_of(name: str) -> AgentPersona:
    return AgentPersona(
        id=f"{PROFILE_PERSONA_PREFIX}{name}",
        display_name=" ".join(word[:1].upper() + word[1:] for word in name.replace("-", "_").split("_") if word) or name,
        role=PROFILE_ROLE_SENTINEL,
        autonomy=AutonomyLevel.PROPOSE_ONLY.value,
        hermes_profile=name,
        include_profile_memory=True,
    )
