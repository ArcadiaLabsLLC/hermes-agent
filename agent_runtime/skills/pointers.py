"""Which folder a skill pointer names, and the skill it resolves to there.

``local/<skill>`` is this machine's shared skills folder; ``realm/<realm>/<skill>`` is that realm's synced
folder, found by realm sync's own location rule (``realm_skills_dir``), never a second path rule here. A
pointer is resolved in its one folder only, so a local and a realm skill with one name never collide
(row ``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``, owner ruling 2026-12-11).
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_sync import realm_skills_dir
from agent_runtime.skills.resolution import SkillResolution, resolve_skill
from agent_runtime.store import RealmStore
from agent_runtime.vocabulary import NotFound, SkillPointer

__layer__ = "stores"


def skill_pointer_folder(pointer: SkillPointer) -> Path | None:
    """The folder ``pointer`` names on this machine; None when it names a realm this machine does not know."""
    if pointer.realm_id is None:
        return get_shared_skills_dir()
    try:
        realm = RealmStore().get(pointer.realm_id)
    except NotFound:
        return None
    return realm_skills_dir(realm)


def resolve_skill_pointer(pointer: SkillPointer) -> SkillResolution:
    """The skill ``pointer`` names, looked up in its own folder alone: ``missing`` for an unknown realm."""
    folder = skill_pointer_folder(pointer)
    if folder is None:
        return SkillResolution(str(pointer), "missing", ())
    return resolve_skill(pointer.skill, roots=[folder])


__all__ = ["resolve_skill_pointer", "skill_pointer_folder"]
