"""A ``SKILL.md`` manifest's parsed frontmatter, memoized by the file's mtime and kept across processes."""

from __future__ import annotations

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


#: D1.05 CF-2: the cross-process tier under the frontmatter memo. The serve writes it back in
#: its pass over what is owed (``serve_process/owed_pass.py``); a CLI child flushes at exit.
_FRONTMATTER_DISK = DiskTier("skill_frontmatter.json")


__all__ = ["cached_skill_frontmatter"]
