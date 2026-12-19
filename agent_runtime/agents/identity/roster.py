"""The persona roster READ: the persisted persona store merged over the config records.

Map: ``agent_runtime/agents/identity/``. This is the one module of the persona roster that reads the agent store,
which is why it sits at ``stores`` and the pure merge it calls (``persona_records``) stays at ``policy``. A ``policy`` module
that needs the roster takes it as an argument from its ``stores``-layer caller
(``persona_assignments.summary``'s ``roster=``) rather than importing this.
"""

from __future__ import annotations

from typing import Any, Iterable

from agent_runtime.store import AgentRuntimeConfig, load_agent_runtime_config, merge_persisted_personas, skill_sources_for

__layer__ = "stores"

__all__ = ["ensure_persisted_personas", "persona_profiles", "persona_skill_sources"]


def _stored_personas():
    from agent_runtime.agents.identity.agent_store import AgentStore

    return AgentStore().list_all()


def ensure_persisted_personas(cfg: AgentRuntimeConfig | None = None):
    """Return the persisted persona store plus data-declared config records."""

    cfg = cfg or load_agent_runtime_config()
    return merge_persisted_personas(_stored_personas(), cfg)


def persona_profiles(personas: Iterable[Any] | None = None) -> dict[str, str | None]:
    """Each persona id's ``hermes_profile``: the one place an agent's profile is held.

    An instance's profile is ``persona_profiles().get(instance.persona_id)``, so a persona
    rebind moves every placement at once. Read once per call, never per row; a caller that
    already holds the roster passes it as ``personas``.
    """

    rows = ensure_persisted_personas() if personas is None else personas
    return {str(p.id): (getattr(p, "hermes_profile", None) or None) for p in rows}


def persona_skill_sources(cfg: AgentRuntimeConfig | None = None) -> dict[str, dict[str, Any]]:
    """Which tier answered each persona's ``skills`` (``persona_records.skill_sources_for``)."""

    cfg = cfg or load_agent_runtime_config()
    return skill_sources_for(_stored_personas(), cfg)
