"""Which agents a profile's home belongs to: an agent's own home, the agents in one, and who still names a chat of it."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.vocabulary import NotFound

__layer__ = "lanes"
__all__ = ["agent_home", "let_go_of_chats", "profile_agent", "profile_seats"]

logger = logging.getLogger(__name__)


def agent_home(persona_id: str) -> Path | None:
    """The home of the agent's own profile, where its turns run and its skills load; None for an unknown agent or one
    with no profile of its own."""

    from agent_runtime.agents.identity.agent_records import read_agent

    try:
        return resolve_persona_profile(read_agent(persona_id)).profile_home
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


def let_go_of_chats(session_ids: Iterable[str]) -> None:
    """No agent names one of the deleted chats as its current one any more. Never raises: the chats are gone already."""

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
    from agent_runtime.agents.identity.persona_assignments.vocabulary import CHAT_BINDING_CLEARED_REASON_DELETED

    gone = set(session_ids)
    try:
        store = PersonaInstanceStore()
        for instance in store.list_all():
            if (named := instance.default_chat_session_id) in gone:
                store.clear_chat_session_binding(instance, session_id=named, reason=CHAT_BINDING_CLEARED_REASON_DELETED)
    except Exception:
        logger.warning("an agent may still name a deleted chat", exc_info=True)


def profile_seats(home: Path) -> list[Any]:
    """The agents (``PersonaInstance``) whose persona owns the profile at ``home``."""

    from agent_runtime.agents.identity.agent_records import profile_personas
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    owners = {p.id for p in profile_personas(home)}
    return [seat for seat in PersonaInstanceStore().list_all() if seat.persona_id in owners] if owners else []
