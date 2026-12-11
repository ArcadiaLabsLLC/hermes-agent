"""Runtime-owned character commands over the existing agent stores.

No placement, profile view or renderer owns a second assignment ledger.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.agents.characters.character_assignment import CharacterAssignmentChange, CharacterAssignmentReason, CharacterAssignmentRefused, validate_character_record
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.agent_store import AgentStore

__layer__ = "stores"


def _character_subject(params: dict[str, Any]):
    kind, record_id, persona_id = params.get("kind"), params.get("id"), params.get("persona_id")
    if not isinstance(kind, str) or kind not in {"instance", "persona"} or not isinstance(record_id, str) or not record_id.strip():
        raise CharacterAssignmentRefused(CharacterAssignmentReason.INVALID, "An exact agent subject is required.")
    if kind == "instance":
        record = PersonaInstanceStore().get(record_id)
        if record.id != record_id or record.persona_id != persona_id:
            raise CharacterAssignmentRefused(CharacterAssignmentReason.INVALID, "Instance and persona identity must match the stored record.")
    else:
        record = next((p for p in ensure_persisted_personas() if p.id == record_id), None)
        if record is None or persona_id != record.id:
            raise CharacterAssignmentRefused(CharacterAssignmentReason.INVALID, "The persona record is unavailable.")
    return record


def read_character_assignment(params: dict[str, Any]) -> dict[str, Any]:
    record = _character_subject(params)
    assignment = validate_character_record(record.character_assignment, persona=params["kind"] == "persona")
    return {"kind": params["kind"], "id": record.id, "persona_id": params["persona_id"], "assignment": assignment,
            "revision": assignment["revision"] if assignment else 0}


def write_character_assignment(params: dict[str, Any], *, restore_previous: bool = False, portrait: dict[str, Any] | None = None) -> dict[str, Any]:
    """Save a choice against the revision the editor read; a subject with no record saves at revision 0."""
    record = _character_subject(params)
    change = CharacterAssignmentChange(params.get("expected_revision"), params.get("mode"), params.get("asset_reference"),
                                       params.get("operation_id"), restore_previous=restore_previous, portrait=portrait)
    if params["kind"] == "instance":
        saved = PersonaInstanceStore().set_character_assignment(record.id, change)
    else:
        saved = AgentStore().save(record, character_change=change)
    assignment = saved.character_assignment
    return {"kind": params["kind"], "id": saved.id, "persona_id": params["persona_id"], "assignment": assignment, "revision": assignment["revision"]}


def restore_character_assignment(params: dict[str, Any]) -> dict[str, Any]:
    """Compensating revision through the same store; ownership never rolls back."""
    return write_character_assignment(params, restore_previous=True)
