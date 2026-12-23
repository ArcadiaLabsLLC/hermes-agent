"""The skills tools' lookups: where ``skill_manage`` writes, the skill walker and inspection helpers, and the sync hash (``tools.skills_tool``, ``tools.skill_manager_tool``, ``tools.skills_sync``).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-SKILLS-TOOLS-PUBLISH-THEIR-LOOKUPS-AND-SYNC-HASH``
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from pathlib import Path

__layer__ = "models"
__all__ = [
    "skill_manage_target",
    "skills_sync_primitives",
    "skills_tool_inspection_doors",
    "skills_walker",
]


def skill_manage_target(name: str, pointed: Callable[[str], tuple[Path | None] | None]) -> Path | None:
    """The package directory ``skill_manage`` would write for ``name`` — upstream's own
    ``tools.skill_manager_tool._find_skill``, so a skill's mode
    (``agent_runtime.skill_review.skill_modes``) and the write it guards resolve one way. None when
    nothing resolves (a create, or an unknown name).

    Upstream's lookup knows no pointers, so from the first call it asks ``pointed`` first: ``(package or None,)`` for
    a name the running agent points at, None for any other, which is upstream's to find."""
    from tools import skill_manager_tool
    from tools.skill_manager_tool import _find_skill

    if not getattr(_find_skill, "asks_the_pointers", False):
        upstream = _find_skill

        @functools.wraps(upstream)
        def _find_skill(name: str):
            # MUTATION: skip the answer and an agent's write to a shared skill edits a local one of the same name.
            if (answer := pointed(name)) is not None:
                return {"path": answer[0]} if answer[0] is not None else None
            return upstream(name)

        _find_skill.asks_the_pointers = True
        setattr(skill_manager_tool, upstream.__name__, _find_skill)
    found = _find_skill(name)
    return found["path"] if found else None


def skills_walker():
    """``tools.skills_tool.find_all_skills`` ITSELF, not a wrapper — read by
    ``prompt_observability.skills_resolver``, whose installed-catalog memo keys
    on the walker's identity so a patched or reloaded walker invalidates it.
    Upstream published the name (the ruling-Q7 widening), so this reads a public door."""
    from tools.skills_tool import find_all_skills

    return find_all_skills


def skills_tool_inspection_doors():
    """``tools.skills_tool``'s ``find_all_skills``, ``sort_skills``,
    ``skill_lookup_path_error``, ``skill_search_dirs`` and ``locate_skill`` ITSELF, in that
    order — read by ``skill_inspection.skill_inspection_reader`` (lane PF-3 moved the reader out
    of ``skills_tool.py``; it binds human inspection to the tool's own discovery and
    collision/trust gates, so a copy would be a second resolver). Held widening row: publish a
    read-only inspection port (catalog rows + locate) on upstream's skills tool. The disabled
    set is not here: the reader takes upstream's public ``agent.skill_utils.
    get_disabled_skill_names``, which ``tools.skills_tool._get_disabled_skill_names`` only
    delegates to (w3-turn, 2026-10-01)."""
    from tools.skills_tool import (
        find_all_skills, locate_skill, skill_lookup_path_error, skill_search_dirs, sort_skills,
    )

    return (find_all_skills, sort_skills, skill_lookup_path_error, skill_search_dirs,
            locate_skill)


def skills_sync_primitives():
    """``(tools.skills_sync.dir_hash, tools.skill_usage.read_skill_name)`` ITSELF (upstream's
    published names since v0.22.3) — read by ``skill_publishability._sync_primitives``, which
    fails closed on any import error. Raises what the import raises."""
    from tools.skill_usage import read_skill_name
    from tools.skills_sync import dir_hash

    return dir_hash, read_skill_name
