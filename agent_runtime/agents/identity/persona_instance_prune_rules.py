"""Which persona instances the office places live (the seeder's placement reader)."""

from __future__ import annotations

from pathlib import Path

from agent_runtime.office import read_actor_dir
from agent_runtime.agents.identity.persona_assignments import canonical_persona_instance_id

__layer__ = "stores"


def placed_persona_instance_ids(store_root: Path) -> list[str]:
    """Instance ids the office under ``store_root`` places live, read as ``OfficeStore`` reads it (a workspace
    is a directory holding ``office.json``; archived placements are not shown, so not counted)."""
    office = store_root / "office"
    placed: set[str] = set()
    for workspace in sorted(office.iterdir()) if office.is_dir() and not office.is_symlink() else []:
        for actor in read_actor_dir(workspace / "actors").actors if (workspace / "office.json").is_file() else []:
            raw = str(getattr(actor, "persona_instance_id", "") or "").strip()
            if raw:
                placed.add(canonical_persona_instance_id(raw, persona_id=actor.persona_id) or raw)
    return sorted(placed)


__all__ = ["placed_persona_instance_ids"]
