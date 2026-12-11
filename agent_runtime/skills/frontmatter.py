"""A ``SKILL.md`` manifest's parsed frontmatter, memoized by the file's mtime and kept across processes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime import idle_turn_keeper
from agent_runtime.store import DiskTier, cached_by_mtime

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.


def cached_skill_frontmatter(skill_md: Path) -> dict[str, Any]:
    """mtime-cached frontmatter parse for a SKILL.md manifest.

    ``skill_runtime_compatibility`` is evaluated per skill, per surface, per
    persona across a snapshot build (~12.9k ``_skills.parse_frontmatter`` calls / ~3.8s
    measured 2026-07-23), yet a manifest's bytes only change when the file
    changes on disk. Cache the (read_text + _skills.parse_frontmatter) by the file's
    identity+mtime+size (``parse_cache.cached_by_mtime``) so repeats within a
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


def _schedule_frontmatter_flush() -> None:
    # The write-back runs on the idle keeper's tick, never on the turn thread. Arming here
    # (a no-op outside a serve) lets a serve that takes no turn flush its boot parses;
    # a CLI child flushes at exit (``parse_cache.flush_disk_tiers``).
    idle_turn_keeper.register_refresh("skill_frontmatter_disk", flush_skill_frontmatter_disk_cache)
    idle_turn_keeper.arm()


#: D1.05 CF-2: the cross-process tier under the frontmatter memo.
_FRONTMATTER_DISK = DiskTier("skill_frontmatter.json", on_dirty=_schedule_frontmatter_flush)


__all__ = ["cached_skill_frontmatter", "flush_skill_frontmatter_disk_cache"]
