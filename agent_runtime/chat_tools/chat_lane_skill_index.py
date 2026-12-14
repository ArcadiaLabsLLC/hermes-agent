"""Category compaction for the skills lent to a worker."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

__layer__ = "stores"

#: The agent attribute the ``_skills_prompt`` seam reads.
COMPACT_ATTR = "_chat_lane_compact_skill_categories"

def _top_category(manifest: Path, root: Path) -> str:
    """The top-level index category of one ``SKILL.md`` — upstream's
    ``_build_snapshot_entry`` rule, cut at the first ``/`` as the demotion is."""

    parts = manifest.relative_to(root).parts
    # Upstream: ``general`` for a bare file, the skill's own directory name for an
    # uncategorised ``<name>/SKILL.md``, else the category path.
    return "general" if len(parts) < 2 else parts[0]


def compact_skill_categories(keep_skills: Iterable[str], roots: list[Path] | None = None) -> frozenset[str]:
    """Every top-level category under ``roots`` that holds none of ``keep_skills``.

    A skill is matched by its directory name or its frontmatter ``name`` (the
    same aliases ``agent_runtime.skills.resolution`` resolves). ``roots`` defaults
    to ``agent.skill_utils.get_all_skills_dirs()`` — call it inside the persona's
    profile context. The per-root registry is the shared, signature-validated
    one, so a warm root costs one listing walk.
    """

    from agent_runtime.skills import skill_root_manifests, skill_search_roots

    if roots is None:
        roots = skill_search_roots()
    keep = {str(s).strip() for s in keep_skills if str(s or "").strip()}
    all_categories: set[str] = set()
    kept: set[str] = set()
    for root in roots:
        for entry in skill_root_manifests(Path(root)):
            skill_dir, manifest = entry.skill_dir, entry.manifest
            try:
                category = _top_category(manifest, Path(root))
            except ValueError:
                continue
            all_categories.add(category)
            names = set(entry.aliases) | ({skill_dir.name} if skill_dir is not None else set())
            if names & keep:
                kept.add(category)
    return frozenset(all_categories - kept)
