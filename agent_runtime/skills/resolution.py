"""Which file backs a skill name: every search root's registry asked once, a duplicate reported as a
collision rather than a winner picked, and which assigned skills a turn must preload."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS
from agent_runtime.skills.policy import skill_source_kind
from agent_runtime.skills.root_registry import SkillRootRegistry, skill_root_registry
from agent_runtime.skills.scan import iter_skill_packages, resolved_path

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
    """``root``'s registry from the caller's map, else read once and kept there."""

    registry = root_registries.get(root_key)
    if registry is None:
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
    return {name: SkillResolution(name, _skill_resolution_status(name, candidates), tuple(candidates))
              for name, candidates in found.items()}


#: The running turn's pointer lookup, bound by ``pointers.skill_pointer_scope`` (which owns the scope and the
#: folders, and imports this module) for that scope alone: a name the bound pointers name resolves in its
#: pointer's folder alone. A context value, so one turn's pointers never answer for another caller.
_POINTER_LOOKUP: ContextVar[Callable[[str], "SkillResolution | None"] | None] = ContextVar(
    "skill_pointer_lookup", default=None)


@contextmanager
def pointer_lookup_scope(lookup: Callable[[str], "SkillResolution | None"]) -> Iterator[None]:
    """Bind the pointer scope's lookup inside the block; ``None`` from it means the name is not pointed and
    resolves as before."""
    token = _POINTER_LOOKUP.set(lookup)
    try:
        yield
    finally:
        _POINTER_LOOKUP.reset(token)


def _pointed(name: str) -> SkillResolution | None:
    # MUTATION: return None here and
    # test_a_local_and_a_realm_skill_with_one_name_each_resolve_for_the_agent_pointing_at_it reddens.
    lookup = _POINTER_LOOKUP.get()
    return lookup(name) if lookup is not None else None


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

    Inside a turn's pointer scope (``pointers.skill_pointer_scope``) a name the agent's pointers name resolves
    in that pointer's folder alone, whatever ``roots`` says; two pointers naming it are a collision.
    """
    name = str(identifier or "").strip()
    if (pointed := _pointed(name)) is not None:
        return pointed
    return resolve_skill_unscoped(name, roots=roots, categorized_identifier=categorized_identifier,
                                  _root_registries=_root_registries)


def resolve_skill_unscoped(
    identifier: str,
    *,
    roots: list[Path] | None = None,
    categorized_identifier: str | None = None,
    _root_registries: dict[str, SkillRootRegistry] | None = None,
) -> SkillResolution:
    """:func:`resolve_skill` over ``roots`` alone, the pointer scope not consulted (a pointer's own lookup)."""
    name = str(identifier or "").strip()
    categorized = str(categorized_identifier or "").strip()
    forms = (name, categorized) if categorized and categorized != name else (name,)
    return _resolve_names({name: forms}, roots, _root_registries if _root_registries is not None else {})[name]


def resolve_skills(
    identifiers: list[str],
    *,
    roots: list[Path] | None = None,
    _root_registries: dict[str, SkillRootRegistry] | None = None,
) -> dict[str, SkillResolution]:
    """Resolve many bare/path identifiers with one registry walk (a pointed name through its pointer)."""
    names = [name for name in dict.fromkeys(str(item or "").strip() for item in identifiers) if name]
    pointed = {name: hit for name in names if (hit := _pointed(name)) is not None}
    rest = [name for name in names if name not in pointed]
    found = _resolve_names({name: (name,) for name in rest}, roots, _root_registries if _root_registries is not None else {}) if rest else {}
    return {name: pointed[name] if name in pointed else found[name] for name in names}


def loader_name(name: str) -> str:
    """``folder/name``, as the skill search answers it, as the path the loader knows. The search names a skill in a
    folder by its declared name, which its own folder need not have. Any other name stays as it is."""
    category, _, declared = name.rpartition("/")
    if not category or resolve_skill(name).candidates:
        return name
    paths = {found.skill_dir.relative_to(found.root) for found in resolve_skill(declared).candidates if found.skill_dir}
    here = [path.as_posix() for path in paths if path.parent.as_posix() == category]
    return here[0] if len(here) == 1 else name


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


#: How a person is told which skills folder a skill lies in, by its root's kind.
_FOLDER_WORDS = {"shared_core": "shared skills", "profile_local": "the agent's own skills"}


def skill_places(resolution: SkillResolution) -> list[str]:
    """Where each skill of a name used more than once lies, for a person to read; empty for any other name."""
    if len(resolution.candidates) < 2:
        return []
    return [f"{_FOLDER_WORDS.get(found.source_kind, found.root.name)}/"
            f"{(found.skill_dir or found.skill_md).relative_to(found.root).as_posix()}" for found in resolution.candidates]


@dataclass(frozen=True, slots=True)
class NamedPackage:
    """One skill of a folder under the bare name a turn loads it by. ``category`` is the folder it lies in, if any.
    ``places`` are all skills of a name used more than once: a turn loads none of them (``loads`` is False), and
    ``package_dir`` is the first."""

    name: str
    category: str | None
    package_dir: Path
    places: tuple[str, ...]
    loads: bool


def named_skill_packages(root: Path) -> list[NamedPackage]:
    """Every skill package under ``root`` once, by bare name, as the resolver answers for that name."""
    first: dict[str, tuple[str | None, Path]] = {}
    packages = [(slug.rpartition("/"), package) for slug, package in iter_skill_packages(root)]
    for (category, _, name), package in sorted(packages, key=lambda entry: entry[0][0] != ""):  # top level first
        first.setdefault(name, (category or None, package))
    if not first:
        return []
    resolved = _resolve_names({name: (name,) for name in first}, [root], {})
    return [NamedPackage(name, category, package, tuple(skill_places(resolved[name])), resolved[name].candidate is not None)
            for name, (category, package) in sorted(first.items())]


__all__ = [
    "NamedPackage", "SkillResolution", "SkillResolutionCandidate", "named_skill_packages", "pointer_lookup_scope",
    "resolve_skill", "resolve_skill_unscoped", "resolve_skills", "skill_places", "skill_search_roots",
]
