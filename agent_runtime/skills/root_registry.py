"""Which ``SKILL.md`` manifests and legacy markdown files one physical skill root holds, under which aliases,
kept per root for the process and rebuilt only when the root's markdown changed."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from agent_runtime.skills.frontmatter import cached_skill_frontmatter
from agent_runtime.skills.scan import entry_stat, listing, resolved_path
from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"
# Import skill_utils only inside functions: upstream's skill_utils reaches this feature's door.

#: One entry: (the package directory, or None for a legacy flat file; the markdown file).
Entry = tuple[Optional[Path], Path]


@dataclass(frozen=True, slots=True)
class SkillRootRegistry:
    fingerprint: tuple[tuple[str, int | None, int | None], ...]
    manifests: tuple[Entry, ...]
    legacy: tuple[Entry, ...]
    manifests_by_alias: dict[str, tuple[Entry, ...]]
    legacy_by_alias: dict[str, tuple[Entry, ...]]
    #: ``manifests`` / ``legacy`` grouped by their file path, in registry order.
    #: ``resolve_skills`` asks "which entries ARE ``<root>/<name>/SKILL.md``"
    #: once per name; scanning the whole tuple for that was names x entries
    #: Path compares (~200 x ~1,150 per persona per snapshot build).
    manifests_by_path: dict[Path, tuple[Entry, ...]] = field(default_factory=dict)
    legacy_by_path: dict[Path, tuple[Entry, ...]] = field(default_factory=dict)
    #: ``realpath`` of an entry's file, filled on first ask. Valid exactly as
    #: long as the registry is: both are keyed on the root's signature.
    resolved_files: dict[Path, Path] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SkillRootManifest:
    skill_dir: Path | None
    manifest: Path
    aliases: frozenset[str]


class _RootRegistryCache:
    """Every physical root's registry, keyed by the resolved root.

    One per process on purpose: a root's manifests are the same files whichever profile reads them, so
    profiles sharing a root share its parsed registry; each entry is checked against the root's signature
    on every read, so a shared entry is never stale.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.by_root: dict[str, SkillRootRegistry] = {}

    def get(self, root_key: str) -> SkillRootRegistry | None:
        with self.lock:
            return self.by_root.get(root_key)

    def put(self, root_key: str, registry: SkillRootRegistry) -> None:
        with self.lock:
            self.by_root[root_key] = registry

    def clear(self) -> None:
        with self.lock:
            self.by_root.clear()


_REGISTRIES = _RootRegistryCache()


def clear_root_registry_cache() -> None:
    """Drop every root's registry; the next read of each root rebuilds it."""

    _REGISTRIES.clear()


register_process_state(__name__, clear_root_registry_cache, holds=("_REGISTRIES",))


def cached_root_registry(root_key: str) -> SkillRootRegistry | None:
    """The registry last built for ``root_key``, without walking the root."""

    return _REGISTRIES.get(root_key)


_walk_state = threading.local()


def skill_root_walks_this_thread() -> int:
    """How many physical-root registry walks this thread has paid for."""

    return int(getattr(_walk_state, "walks", 0))


def reset_skill_root_walks_for_tests() -> None:
    """Test hook — zero this thread's walk counter."""

    _walk_state.walks = 0


def skill_root_rebuilds_this_thread() -> int:
    """Registry REBUILDS (signature moved: candidates re-filtered, frontmatter
    re-read) this thread has paid for. A warm turn's answer is 0."""

    return int(getattr(_walk_state, "rebuilds", 0))


def _note(counter: str) -> None:
    setattr(_walk_state, counter, int(getattr(_walk_state, counter, 0)) + 1)


#: h-chatperf: a turn-scoped ``_root_registries`` map for callers that cannot be
#: handed one. Upstream's ``skill_view`` resolves through ``resolve_skill`` with
#: no map, so a preload paid a second walk per root on top of the policy's own.
_SCOPED_ROOT_REGISTRIES: ContextVar[Optional[dict[str, Any]]] = ContextVar(
    "hermes_scoped_skill_root_registries", default=None
)


@contextmanager
def skill_root_registry_scope(registries: Optional[dict[str, Any]]) -> Iterator[None]:
    """Let every resolve in this context share *registries* (no-op for ``None``).

    Bound only around a turn's pre-admit assembly, never around the model run,
    so a skill the agent writes mid-turn is still seen by its own next resolve.
    """

    if registries is None:
        yield
        return
    token = _SCOPED_ROOT_REGISTRIES.set(registries)
    try:
        yield
    finally:
        _SCOPED_ROOT_REGISTRIES.reset(token)


def registries_for_call(explicit: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The caller's map, else the scope's, else a fresh one."""

    if explicit is not None:
        return explicit
    scoped = _SCOPED_ROOT_REGISTRIES.get()
    return scoped if scoped is not None else {}


def skill_root_manifests(root: Path) -> tuple[SkillRootManifest, ...]:
    """Public, signature-validated manifests and resolver aliases for one root."""
    registry = skill_root_registry(root)
    aliases: dict[Path, set[str]] = {}
    for alias, entries in registry.manifests_by_alias.items():
        for _, manifest in entries:
            aliases.setdefault(manifest, set()).add(alias)
    return tuple(SkillRootManifest(directory, manifest, frozenset(aliases.get(manifest, ())))
                 for directory, manifest in registry.manifests)


def _group_by_path(entries: tuple[Entry, ...]) -> dict[Path, tuple[Entry, ...]]:
    """Registry entries keyed by their file, order kept (``Path`` hash agrees with ``==``)."""

    grouped: dict[Path, list[Entry]] = {}
    for entry in entries:
        grouped.setdefault(entry[1], []).append(entry)
    return {path: tuple(group) for path, group in grouped.items()}


def _group_by_alias(pairs: list[tuple[str, Entry]]) -> dict[str, tuple[Entry, ...]]:
    grouped: dict[str, list[Entry]] = {}
    for alias, entry in pairs:
        grouped.setdefault(alias, []).append(entry)
    return {alias: tuple(group) for alias, group in grouped.items()}


def _is_package_owned_markdown(path: Path, search_root: Path) -> bool:
    """True when a legacy Markdown candidate belongs to an ancestor directory skill."""
    try:
        relative = path.relative_to(search_root)
    except ValueError:
        return False
    return any(
        (search_root.joinpath(*relative.parts[:depth]) / "SKILL.md").is_file()
        for depth in range(1, len(relative.parts))
    )


def _descend_following_links(entry: os.DirEntry, seen_links: set[str]) -> bool:
    """Walk into this directory? Symlinked ones are followed (as
    ``os.walk(followlinks=True)`` does) but once each, so a cycle ends."""

    try:
        if not entry.is_dir():
            return False
        if not entry.is_symlink():
            return True
    except OSError:
        return False
    real = os.path.realpath(entry.path)
    if real in seen_links:
        return False
    seen_links.add(real)
    return True


def _skill_root_signature(root: Path) -> tuple[tuple[str, int | None, int | None], ...]:
    """Every ``*.md`` under *root*, as (path, mtime_ns, size).

    The registry's validation key (h-chatperf, 2026-10-03). It used to be the
    registry's own candidate list -- ``iter_skill_index_files`` plus an
    ``rglob("*.md")`` filtered through ``is_skill_support_path`` and
    ``_is_package_owned_markdown`` (an ``exists()`` per ancestor per file) --
    stat'ed one path at a time: ~220 ms a root warm on the operator's ~1,150
    skill files, paid three to four times a turn and again per profile root in
    every snapshot build. This is one ``os.scandir`` walk whose stats come with
    the directory listing on Windows: ~15 ms a root.

    **Why it invalidates correctly.** It is a SUPERSET of everything the
    registry reads: every manifest and every legacy candidate is a ``*.md`` file
    under the root (this walk follows directory symlinks, as
    ``iter_skill_index_files`` does, and prunes nothing, as ``rglob`` does not),
    and the two filters only ask whether some ``SKILL.md`` exists -- also a
    ``*.md`` file here. Upstream retired org-token gating, so no non-markdown
    marker participates in the scan. An add, delete,
    rename or content write of any input moves this tuple; a change to a file
    the registry ignores costs one rebuild and nothing else.
    """
    stamps: list[tuple[str, int | None, int | None]] = []
    seen_links: set[str] = set()
    stack = [str(root)]
    while stack:
        for entry in listing(stack.pop()):
            if _descend_following_links(entry, seen_links):
                stack.append(entry.path)
            elif entry.name.endswith(".md"):
                stamps.append((entry.path, *entry_stat(entry)))
    stamps.sort()
    return tuple(stamps)


def _build_registry(root: Path, fingerprint: tuple[tuple[str, int | None, int | None], ...]) -> SkillRootRegistry:
    """Read the root's candidates and their aliases (the cost a moved signature pays)."""
    from agent import skill_utils as _skills

    manifests = list(_skills.iter_skill_index_files(root, "SKILL.md"))
    legacy = [
        path
        for path in root.rglob("*.md")
        if (path.name != "SKILL.md" and not _skills.is_skill_support_path(path)
            and not _is_package_owned_markdown(path, root))
    ]
    manifest_aliases: list[tuple[str, Entry]] = []
    for manifest in manifests:
        # The one parser of a manifest (D1.05 CF-1): the compatibility pass reads
        # the same file through it, so a cold build parses each manifest once.
        declared = str(cached_skill_frontmatter(manifest).get("name") or "").strip()
        for alias in {manifest.parent.name, declared} - {""}:
            manifest_aliases.append((alias, (manifest.parent, manifest)))
    manifest_entries = tuple((manifest.parent, manifest) for manifest in manifests)
    legacy_entries: tuple[Entry, ...] = tuple((None, path) for path in legacy)
    return SkillRootRegistry(
        fingerprint,
        manifest_entries,
        legacy_entries,
        _group_by_alias(manifest_aliases),
        _group_by_alias([(path.stem, (None, path)) for path in legacy]),
        _group_by_path(manifest_entries),
        _group_by_path(legacy_entries),
    )


def skill_root_registry(root: Path) -> SkillRootRegistry:
    """Return the candidate registry for one physical skill root.

    Validated by :func:`_skill_root_signature` (every markdown file under the
    root). A changed root rebuilds only its own
    registry; unchanged roots reuse parsed frontmatter across profiles, turns
    and snapshot builds.

    **This function always touches the filesystem**, since h-chatperf only as
    one listing walk: the candidate filtering and the frontmatter reads run only
    when the signature moved. A caller that wants to avoid even the walk shares
    a ``_root_registries`` map for the life of one turn -- chat-turn-prep CP-5
    -- or binds one with :func:`skill_root_registry_scope`.
    """
    _note("walks")
    root_key = str(resolved_path(root))
    # Taken BEFORE the candidates are read: a write landing during the rebuild
    # leaves the stored signature older than the content, so the next call
    # rebuilds again -- never the other way round.
    is_dir = root.is_dir()
    fingerprint = _skill_root_signature(root) if is_dir else ()
    cached = _REGISTRIES.get(root_key)
    if cached is not None and cached.fingerprint == fingerprint:
        return cached
    if is_dir:
        _note("rebuilds")
        registry = _build_registry(root, fingerprint)
    else:
        registry = SkillRootRegistry(fingerprint, (), (), {}, {})
    _REGISTRIES.put(root_key, registry)
    return registry


__all__ = [
    "Entry", "SkillRootManifest", "SkillRootRegistry", "cached_root_registry", "clear_root_registry_cache",
    "registries_for_call", "reset_skill_root_walks_for_tests", "skill_root_manifests", "skill_root_rebuilds_this_thread",
    "skill_root_registry", "skill_root_registry_scope", "skill_root_walks_this_thread",
]
