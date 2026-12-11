"""Which folder a skill pointer names, and the skill it resolves to there.

``local/<skill>`` is this machine's shared skills folder; ``realm/<realm>/<skill>`` is that realm's synced
folder, found by realm sync's own location rule (``realm_skills_dir``), never a second path rule here. A
pointer is resolved in its one folder only, so a local and a realm skill with one name never collide
(row ``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``, owner ruling 2026-12-11).

A realm's folder is written by other members' publishes, so a realm package is admitted here, at resolution:
one the realm-sync admission scan refuses (:func:`agent_runtime.sync_admission.refuse_package`: a secret or a
forbidden path among its files) resolves ``refused`` and no agent loads it.
"""

from __future__ import annotations

import logging
from pathlib import Path

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_sync import realm_skills_dir
from agent_runtime.skills.content_hash import skill_package_content_hash
from agent_runtime.skills.resolution import SkillResolution, resolve_skill
from agent_runtime.store import RealmStore
from agent_runtime.sync_admission import refuse_package
from agent_runtime.vocabulary import NotFound, SkillPointer, register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

#: realm package content hash -> did the admission scan refuse it. One per process on purpose: the scan reads
#: every file of the package, and a pointer resolves on every turn that loads it; the key is the package's
#: content, so an edit or a pull that changes it misses and is scanned again. (The content hash leaves out
#: dot-prefixed and excluded files, which no agent loads and a publish never commits.) Cleared whole when it
#: reaches ``_ADMISSION_CACHE_MAX``.
_ADMISSION_CACHE: dict[str, bool] = {}

_ADMISSION_CACHE_MAX = 1024


def clear_admission_cache() -> None:
    """Drop every memoized admission decision; the next resolution scans again."""
    _ADMISSION_CACHE.clear()


register_process_state(__name__, clear_admission_cache, holds=("_ADMISSION_CACHE",))


def skill_pointer_folder(pointer: SkillPointer) -> Path | None:
    """The folder ``pointer`` names on this machine; None when it names a realm this machine does not know."""
    if pointer.realm_id is None:
        return get_shared_skills_dir()
    try:
        realm = RealmStore().get(pointer.realm_id)
    except NotFound:
        return None
    return realm_skills_dir(realm)


def _admission_refuses(skill: str, package_dir: Path, skill_md: Path) -> bool:
    """Does the admission scan refuse this realm package? Memoized by its content hash."""
    content = skill_package_content_hash(package_dir, skill_md)
    refused = _ADMISSION_CACHE.get(content)
    if refused is None:
        refusal = refuse_package(skill, package_dir)
        if refusal is not None:
            logger.warning("realm skill package refused at resolution: %s (%s)", skill, refusal.code)
        refused = refusal is not None
        if len(_ADMISSION_CACHE) >= _ADMISSION_CACHE_MAX:
            _ADMISSION_CACHE.clear()
        _ADMISSION_CACHE[content] = refused
    return refused


def resolve_skill_pointer(pointer: SkillPointer) -> SkillResolution:
    """The skill ``pointer`` names, looked up in its own folder alone: ``missing`` for an unknown realm,
    ``refused`` for a realm package the admission scan refuses."""
    folder = skill_pointer_folder(pointer)
    if folder is None:
        return SkillResolution(str(pointer), "missing", ())
    resolution = resolve_skill(pointer.skill, roots=[folder])
    candidate = resolution.candidate
    # MUTATION: drop this gate and test_a_realm_pointer_to_a_package_holding_a_secret_does_not_resolve reddens.
    if pointer.realm_id is not None and candidate is not None and candidate.skill_dir is not None:
        if _admission_refuses(pointer.skill, candidate.skill_dir, candidate.skill_md):
            return SkillResolution(str(pointer), "refused", ())
    return resolution


__all__ = ["clear_admission_cache", "resolve_skill_pointer", "skill_pointer_folder"]
