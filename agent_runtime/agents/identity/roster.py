"""The persona roster READ: the persisted persona store merged over the config records.

Map: ``agent_runtime/agents/identity/``. This is the one module of the persona roster that reads the agent store,
which is why it sits at ``stores`` and the pure merge it calls (``persona_records``) stays at ``policy``. A ``policy`` module
that needs the roster takes it as an argument from its ``stores``-layer caller
(``agent_views.summary``'s ``roster=``) rather than importing this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable

from agent_runtime.agents.catalog import SHIPPED_AGENTS
from agent_runtime.runtime_config import AgentRuntimeConfig, load_agent_runtime_config, merge_persisted_personas

if TYPE_CHECKING:
    from agent_runtime.vocabulary import AgentPersona, ModelChoice

__layer__ = "stores"

__all__ = ["ensure_persisted_personas", "name_is_taken", "persisted_agent_models", "persona_profiles"]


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


def persisted_agent_models(config=None) -> list[ModelChoice]:
    """The model every persisted agent's profile names, over ``config``'s roster (the serve profile's when
    omitted)."""

    from agent_runtime.agent_readiness import persona_profile_model

    return [persona_profile_model(persona) for persona in ensure_persisted_personas(config)]


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def name_is_taken(name: str, roster: list[AgentPersona] | None = None, *, excluding: str | None = None) -> bool:
    """``name`` equals, ignoring case and spacing, a shipped agent's or any agent's name."""

    key = _name_key(name)
    names = [agent.name for agent in SHIPPED_AGENTS if agent.id != excluding]
    personas = roster if roster is not None else ensure_persisted_personas()
    names += [persona.display_name for persona in personas if persona.id != excluding]
    return any(_name_key(existing) == key for existing in names)
