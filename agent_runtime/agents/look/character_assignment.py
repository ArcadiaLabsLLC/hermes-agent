"""Which character an agent instance shows: its own choice, else its agent's, read live."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from agent_runtime.agents.character_choice import CharacterAssignmentRefused, effective_assignment, validate_character_record

__layer__ = "models"


def resolve_character_assignment(instance: Any, persona: Any) -> dict[str, Any]:
    """A read projection; inheritance follows the persona live, never a copy."""
    try:
        own = validate_character_record(getattr(instance, "character_assignment", None))
        default = validate_character_record(getattr(persona, "character_assignment", None), persona=True)
    except CharacterAssignmentRefused as exc:
        return {"authority": "unavailable", "reason": exc.reason.value}
    effective = effective_assignment(own, default)
    return {
        "instance": deepcopy(own), "persona": deepcopy(default),
        "authority": "record" if own is not None else "legacy",
        "mode": effective["mode"] if effective else "inherit",
        "asset_reference": effective.get("asset_reference") if effective else None,
    }
