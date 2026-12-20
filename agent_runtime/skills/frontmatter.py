"""A ``SKILL.md`` manifest's parsed frontmatter, memoized by the file's mtime and kept across processes, and the
one coherent read per manifest a request's preparation takes (:class:`SkillPreparationEpoch`)."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from agent_runtime.store import DiskTier
from agent_runtime.vocabulary import cached_by_mtime

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.


def cached_skill_frontmatter(skill_md: Path) -> dict[str, Any]:
    """mtime-cached frontmatter parse for a SKILL.md manifest.

    ``skill_runtime_compatibility`` is evaluated per skill, per surface, per
    persona across a snapshot build (~12.9k ``_skills.parse_frontmatter`` calls / ~3.8s
    measured 2026-07-23), yet a manifest's bytes only change when the file
    changes on disk. Cache the (read_text + _skills.parse_frontmatter) by the file's
    identity+mtime+size (``file_memo.cached_by_mtime``) so repeats within a
    build are free while an on-disk edit invalidates the entry. Behavior is
    identical to the inline parse on a cache miss; the result is read-only, never
    mutated, so sharing the cached dict is safe.
    """
    from agent import skill_utils as _skills

    def _load(path: Path) -> dict[str, Any]:
        frontmatter, _ = _skills.parse_frontmatter(path.read_text(encoding="utf-8"))
        return frontmatter if isinstance(frontmatter, dict) else {}

    return cached_by_mtime(skill_md, _load, default={}, disk=_FRONTMATTER_DISK)


def flush_skill_frontmatter_disk_cache() -> bool:
    """Write this process's fresh frontmatter parses to the store's derived cache."""
    return _FRONTMATTER_DISK.flush()


#: D1.05 CF-2: the cross-process tier under the frontmatter memo. The write-back runs on the serve's idle
#: tick, never on the turn thread (the store's dirty hook arms it); a CLI child flushes at exit.
_FRONTMATTER_DISK = DiskTier("skill_frontmatter.json")


class SkillPreparationEpoch:
    """One coherent manifest read per candidate during request preparation.

    Callers opt in explicitly; ordinary compatibility/tool authorization never
    consults this snapshot. Close before the provider boundary. New requests
    validate stamps again through the existing parse owner, including replacement.
    """
    def __init__(self):
        self._frontmatter: dict[str, Any] = {}
        self._closed = False

    def frontmatter(self, path: Path):
        key = os.path.normcase(str(path.absolute()))
        if self._closed:
            return cached_skill_frontmatter(path)
        if key not in self._frontmatter:
            self._frontmatter[key] = copy.deepcopy(cached_skill_frontmatter(path))
        return copy.deepcopy(self._frontmatter[key])

    def invalidate(self):
        self._frontmatter.clear()

    def close(self):
        self.invalidate()
        self._closed = True


__all__ = ["SkillPreparationEpoch", "cached_skill_frontmatter", "flush_skill_frontmatter_disk_cache"]
