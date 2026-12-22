"""What an Eternia update does to an install's shipped agents: a local edit made under an older build is reset.

The record, the profile's ``SOUL.md`` and each seat's own skills, character and name go back to the build's; a seat
keeps its model lane. How a reference reads and what counts as an edit is ``agents.shipped_records``'s.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from agent_runtime.agents.catalog import ShippedAgent
from agent_runtime.agents.shipped_records import _current, _profile_soul_path, _seat_changes, _soul_edited, shipped_reference
from agent_runtime.vocabulary import AgentPersona

__layer__ = "stores"

__all__ = ["prepare_save", "sync_shipped_agents"]

_LOG = logging.getLogger(__name__)


def _reset_stale_soul(shipped: ShippedAgent) -> None:
    path = _profile_soul_path(shipped)
    soul = shipped.soul_text()
    if soul is None or path is None or not path.parent.is_dir() or not _soul_edited(shipped):
        return
    path.write_text(soul, encoding="utf-8")


def _reset_stale_seats(shipped: ShippedAgent) -> None:
    """Clear a changed seat's skills, character and name; its model lane stays (owner answer 2)."""

    from agent_runtime.agents.character_choice import CharacterAssignmentChange, CharacterAssignmentMode
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    store = PersonaInstanceStore()
    for seat in store.scan_all().instances:
        if seat.persona_id != shipped.id:
            continue
        changes = _seat_changes(seat, shipped)
        fields: dict[str, Any] = {}
        if "skill_overrides" in changes:
            fields["skill_overrides"] = None
        if "display_name" in changes:
            fields.update(display_name=shipped.name, display_name_custom=False)
        if fields:
            store.patch_fields(seat.id, **fields)
        if "character_assignment" in changes:
            revision = seat.character_assignment.get("revision", 0)
            store.set_character_assignment(
                seat.id, CharacterAssignmentChange(revision, CharacterAssignmentMode.INHERIT, None, f"shipped-update-{shipped.version}"),
            )
        if changes:
            _LOG.info("shipped agent %s updated: seat %s reset %s", shipped.id, seat.id, ", ".join(changes))


def prepare_save(persona: AgentPersona, stored_version: str | None) -> AgentPersona:
    """Stamp a reference with this build's version as it is written.

    A record last written under an older build has its local edit reset by the
    update: the SOUL file goes back to the build's text before the stamp moves,
    so the edit cannot come back as a change made under this build.
    """

    shipped = shipped_reference(persona)
    if shipped is None:
        return persona
    if stored_version != shipped.version:
        _reset_stale_soul(shipped)
        _reset_stale_seats(shipped)
    return replace(persona, bundled_version=shipped.version)


def sync_shipped_agents() -> list[str]:
    """Persist the update's reset on every reference written under an older build."""

    from agent_runtime.agents.identity.agent_store import AgentStore

    store = AgentStore()
    synced: list[str] = []
    for persona in store.list_all():
        shipped = shipped_reference(persona)
        if shipped is None or _current(persona, shipped):
            continue
        store.save(persona)
        synced.append(persona.id)
    if synced:
        _LOG.info("shipped agents updated to this build: %s", ", ".join(synced))
    return synced
