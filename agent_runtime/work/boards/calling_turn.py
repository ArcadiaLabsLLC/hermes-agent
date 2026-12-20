"""The persona instance whose live turn is calling a Work tool (the row tool, the course tool).

Read from the turn binding (``current_persona_turn_agent``), never from a tool argument: a tool acts for the agent
that is running, and nothing it is handed can name another.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["calling_instance"]


def calling_instance() -> Any | None:
    """The calling turn's persona instance record, else None (no persona turn, or an unreadable instance)."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_turn import persona_instance_of
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    instance_id = persona_instance_of(agent) if agent is not None else None
    if not instance_id:
        return None
    try:
        return PersonaInstanceStore().get(instance_id)
    except Exception:  # an unreadable instance is "no persona"; the caller refuses
        return None
