"""Which agents a profile's home belongs to: an agent's own home, the agents in one, and who still names a chat of it."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.vocabulary import NotFound

__layer__ = "lanes"
__all__ = ["agent_home", "let_go_of_chat", "profile_agent", "profile_seats"]

logger = logging.getLogger(__name__)


def agent_home(persona_id: str) -> Path | None:
    """The home of the agent's own profile, where its turns run and its skills load; None for an unknown agent or one
    with no profile of its own."""

    from agent_runtime.agents.identity.agent_store import AgentStore

    try:
        return resolve_persona_profile(AgentStore().get(persona_id)).profile_home
    except NotFound:
        return None


def profile_agent(home: Path, instance_id: object) -> tuple[str, str] | None:
    """``(persona id, canonical instance id)`` of the agent ``instance_id`` names when its persona owns the profile at
    ``home``; None for an unknown or retired instance, an unknown agent, or another profile's."""

    from agent_runtime.agents.identity.persona_assignments.identity_lookup import instance_for_id
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    found = instance_for_id(instance_id, PersonaInstanceStore().list_all()) if isinstance(instance_id, str) else None
    if found is None:
        return None
    own = agent_home(found[1].persona_id)
    return (found[1].persona_id, found[0]) if own is not None and own.resolve() == home.resolve() else None


def let_go_of_chat(session_id: str) -> list[str]:
    """No agent names the deleted chat as its current one any more; the ids of those that did. Never raises: the chat
    is gone already."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
    from agent_runtime.agents.identity.persona_assignments.vocabulary import CHAT_BINDING_CLEARED_REASON_DELETED

    try:
        store = PersonaInstanceStore()
        # MUTATION: answer [] and test_a_chat_changed_on_the_session_owner's agent names a chat that is gone.
        return [instance.id for instance in store.list_all() if store.clear_chat_session_binding(
            instance, session_id=session_id, reason=CHAT_BINDING_CLEARED_REASON_DELETED) is not None]
    except Exception:
        logger.warning("an agent may still name the deleted chat %s", session_id, exc_info=True)
        return []


def profile_seats(home: Path) -> list[Any]:
    """The agents (``PersonaInstance``) whose persona owns the profile at ``home``."""

    from agent_runtime.agents.identity.agent_store import profile_personas
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    owners = {p.id for p in profile_personas(home)}
    return [seat for seat in PersonaInstanceStore().list_all() if seat.persona_id in owners] if owners else []
