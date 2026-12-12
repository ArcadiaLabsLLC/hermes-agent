"""Which file backs a skill name: every search root's registry asked once, a duplicate reported as a
collision rather than a winner picked, and which assigned skills a turn must preload."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS
from agent_runtime.skills.policy import skill_runtime_compatibility, skill_source_kind
from agent_runtime.skills.root_freshness import TurnRootRegistries, needs_fresh_walk, registry_for_turn, walk_served_roots
from agent_runtime.skills.root_registry import SkillRootRegistry, registries_for_call, skill_root_registry
from agent_runtime.skills.scan import resolved_path

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.


@dataclass(frozen=True, slots=True)
class SkillResolutionCandidate:
    """One filesystem skill candidate returned by the canonical resolver."""

    root: Path
    skill_dir: Path | None
    skill_md: Path
    source_kind: str

@dataclass(frozen=True, slots=True)
class SkillResolution:
    """Deterministic filesystem resolution for one skill identifier.

    ``status`` is one of ``resolved``, ``missing``, or ``collision``, and ``refused`` for a realm skill
    pointer whose package the admission scan refuses (``pointers.resolve_skill_pointer``).  Callers
    must never choose a winner for a collision: the point of this result is to
    make the catalog, loader, readiness checks, and prompt receipts agree.
    """

    identifier: str
    status: str
    candidates: tuple[SkillResolutionCandidate, ...]

    @property
    def candidate(self) -> SkillResolutionCandidate | None:
        return self.candidates[0] if self.status == "resolved" else None


def skill_search_roots() -> list[Path]:
    """``agent.skill_utils.get_all_skills_dirs()`` for the active profile.

    The fork memoized this per profile (h-readiness, 2026-10-05) while upstream's config cache
    held ONE entry. Since v0.23.1 upstream's ``agent.skill_utils`` keeps a
    multi-entry raw-config cache, so a build that binds each persona's profile in turn parses
    each ``config.yaml`` once either way (FH-SKILL-SEARCH-ROOTS-CACHE-REDUNDANT); the memo is gone.
    """
    from agent import skill_utils as _skills

    return list(_skills.get_all_skills_dirs())


def _registry_in(root_registries: dict[str, Any], root: Path, root_key: str) -> SkillRootRegistry:
    """``root``'s registry from the caller's map, else read once and kept there.

    h-warm-phases: a turn's pre-admit map (``TurnRootRegistries``) reads the process cache and
    queues the root for a re-walk after ``request_sent``; every other map walks.
    """

    registry = root_registries.get(root_key)
    if registry is None:
        if isinstance(root_registries, TurnRootRegistries):
            registry = registry_for_turn(root, root_key, root_registries)
        else:
            registry = skill_root_registry(root)
        root_registries[root_key] = registry
    return registry


def _resolve_names(
    lookups: dict[str, tuple[str, ...]], roots: list[Path] | None, root_registries: dict[str, Any],
) -> dict[str, SkillResolution]:
    """Resolve each name in ``lookups``: its path forms (``<root>/<lookup>/SKILL.md`` and ``<root>/<lookup>.md``
    for every lookup) and its alias, over every root, one registry per root.

    chat-turn-prep CP-5: ``root_registries`` is the in/out accumulator a turn shares, so every name it
    resolves pays one walk per root, not one each. h-readiness: a candidate's ``realpath`` lives on the
    registry it came from; a root's kind is classified once.
    """
    search_roots = list(roots) if roots is not None else skill_search_roots()
    found: dict[str, list[SkillResolutionCandidate]] = {name: [] for name in lookups}
    seen: dict[str, set[Path]] = {name: set() for name in lookups}
    for root in search_roots:
        registry = _registry_in(root_registries, root, str(resolved_path(root)))
        kind = skill_source_kind(root)
        for name, forms in lookups.items():
            entries = [
                *(entry for form in forms for entry in (*registry.manifests_by_path.get(root / form / "SKILL.md", ()),
                                                        *registry.legacy_by_path.get((root / form).with_suffix(".md"), ()))),
                *registry.manifests_by_alias.get(name, ()),
                *registry.legacy_by_alias.get(name, ()),
            ]
            for skill_dir, skill_md in entries:
                key = registry.resolved_files.get(skill_md)
                if key is None:
                    key = registry.resolved_files[skill_md] = resolved_path(skill_md)
                if key not in seen[name]:
                    seen[name].add(key)
                    found[name].append(SkillResolutionCandidate(root, skill_dir, skill_md, kind))
    result = {name: SkillResolution(name, _skill_resolution_status(name, candidates), tuple(candidates))
              for name, candidates in found.items()}
    if needs_fresh_walk(root_registries, result):
        walk_served_roots(root_registries)
        return _resolve_names(lookups, roots, root_registries)
    return result


def resolve_skill(
    identifier: str,
    *,
    roots: list[Path] | None = None,
    categorized_identifier: str | None = None,
    _root_registries: dict[str, SkillRootRegistry] | None = None,
) -> SkillResolution:
    """Resolve a filesystem skill through the one ordered runtime registry.

    Plugin-qualified skills remain owned by the plugin registry.  This function
    owns every filesystem skill lookup, including direct/nested/frontmatter-name
    and legacy flat-file forms.  Duplicate candidates produce ``collision``;
    root ordering is descriptive only and never silently selects a winner.
    ``categorized_identifier`` adds one more path form, never an alias.
    """
    name = str(identifier or "").strip()
    categorized = str(categorized_identifier or "").strip()
    forms = (name, categorized) if categorized and categorized != name else (name,)
    return _resolve_names({name: forms}, roots, registries_for_call(_root_registries))[name]


def resolve_skills(
    identifiers: list[str],
    *,
    roots: list[Path] | None = None,
    _root_registries: dict[str, SkillRootRegistry] | None = None,
) -> dict[str, SkillResolution]:
    """Resolve many bare/path identifiers with one registry walk."""
    names = [name for name in dict.fromkeys(str(item or "").strip() for item in identifiers) if name]
    return _resolve_names({name: (name,) for name in names}, roots, registries_for_call(_root_registries))


def _skill_resolution_status(
    identifier: str, candidates: list[SkillResolutionCandidate]
) -> str:
    if not candidates:
        return "missing"
    if len(candidates) != 1:
        return "collision"
    if (
        identifier in CANONICAL_SHARED_SKILL_IDS
        and candidates[0].source_kind != "shared_core"
    ):
        return "invalid_source"
    return "resolved"


def required_preload_skill_ids(
    identifiers: list[str],
    *,
    surface: str,
    root_node_mode: bool = False,
    _root_registries: dict[str, SkillRootRegistry] | None = None,
) -> list[str]:
    """Return assigned skills whose resolved policy requires model loading.

    ``_root_registries`` is chat-turn-prep CP-5's shared walk: the mission-chat
    handler hands the same map to this call and to the prompt-observability
    resolver, so the preload policy and the observability row are answered from
    ONE registry snapshot per physical root per turn instead of one each.
    """

    names = list(dict.fromkeys(str(item or "").strip() for item in identifiers))
    names = [name for name in names if name]
    resolutions = resolve_skills(names, _root_registries=_root_registries)
    required: list[str] = []
    for name in names:
        resolution = resolutions[name]
        compatibility = skill_runtime_compatibility(
            resolution.candidate,
            surface=surface,
            root_node_mode=root_node_mode,
            preparation_epoch=(_root_registries.preparation_epoch
                               if isinstance(_root_registries, TurnRootRegistries) else None),
        )
        if (
            resolution.status == "resolved"
            and compatibility.get("compatible")
            and compatibility.get("load_policy") == "required_preload"
        ):
            required.append(name)
    return required


__all__ = [
    "SkillResolution", "SkillResolutionCandidate", "required_preload_skill_ids", "resolve_skill", "resolve_skills",
    "skill_search_roots",
]
