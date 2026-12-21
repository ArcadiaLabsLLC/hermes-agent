"""The charsheet package's door onto upstream's PUBLIC pixel machinery (program ruling Q5: one per fork package).

Every public upstream ``agent.pet`` name the charsheet package reads is imported HERE, so a weekly upstream merge
that renames one breaks this file and nothing else. The private ``agent.pet`` names the package reads (the cell fit,
the residue rule, strip frame geometry, the prompt's spacing math and chroma key) are reached through
``agent_runtime/upstream_doors/pet_art.py`` instead (owner ruling 2026-12-11, "Yes, both"), each with its own hook-PR row.

Layer: ``models`` -- the lowest, so every module of the package may read a door.
"""

from __future__ import annotations

# --- Upstream reuse (the ONE intentional drift surface for public names) -----
# House policy: import upstream pixel machinery, never edit or copy it.
# `CELL_WIDTH`/`CELL_HEIGHT` come along because upstream's cell fit hardcodes that cell geometry: a spec with a
# different frame size must be refused rather than silently re-fitted to 192x208.
# Centralized in this ONE block so an upstream rename breaks loudly, at import time, in a single place (plan §A-6).
from agent.pet.generate import imagegen
from agent.pet.generate.atlas import CELL_HEIGHT, CELL_WIDTH, extract_strip_frames, normalize_cells, remove_background
from agent_runtime.agents.characters.charsheet.encoding import atlas_to_webp_bytes

__layer__ = "models"

__all__ = [
    "CELL_HEIGHT",
    "CELL_WIDTH",
    "atlas_to_webp_bytes",
    "charsheet_setting",
    "extract_strip_frames",
    "imagegen",
    "normalize_cells",
    "remove_background",
]


def charsheet_setting(key: str, default):
    """The harness setting ``charsheet_<key>`` (``plugins.entries.eternia-harness
    .settings``), read at call time through ``agent_runtime.harness_settings`` —
    which still reads the legacy ``charsheet.<key>`` during the transition.
    """
    from agent_runtime.runtime_config import harness_setting

    return harness_setting(f"charsheet_{key}", default)
