"""Which skills a persona can reach: the resolver, the accessible set, the installed catalog memo.

Separate because it walks the skill roots on disk (the build's costliest read)
behind one TTL memo.
"""

from __future__ import annotations

import contextvars
import threading
import time
from typing import Any, Iterable

from agent_runtime.vocabulary import register_process_state
from agent_runtime.upstream_doors import skills_walker
from agent_runtime.vocabulary import safe_assignment_token
from hermes_cli.profiles import get_profile_dir

__layer__ = "stores"
__all__ = [
    "_SkillObservabilityResolver",
    "_accessible_skills_context",
    "_installed_skill_catalog",
    "_skill_candidate_content_hash",
    "catalog_name",
]


def _profile_snapshot_skill_names(profile: str) -> list[str]:
    """Skill names compiled into the profile's prompt (the skills snapshot).

    Used when a persona declares no per-agent skill subset (e.g. a bare profile
    identity) — the profile still compiles its skills snapshot into the prompt,
    so reporting zero would contradict the loaded `.skills_prompt_snapshot.json`.
    """
    try:
        profile_dir = get_profile_dir(profile)
    except Exception:
        return []
    if profile_dir is None:
        return []
    path = profile_dir / ".skills_prompt_snapshot.json"
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = data.get("skills") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    names: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            name = str(entry.get("skill_name") or entry.get("frontmatter_name") or "").strip()
            if name:
                names.append(name)
    return names


class _SkillObservabilityResolver:
    """Build-scoped skill registry + content-receipt cache.

    ``resolve_skill`` intentionally performs an exhaustive collision-safe walk.
    Calling it in a nested persona×skill loop turned one snapshot into hundreds
    of recursive walks.  This resolver preserves the exact same authoritative
    resolver semantics through ``resolve_skills`` while batching every name
    known for one effective root set.  A different profile/root set gets an
    isolated registry entry; package hashes are memoized only for this build.
    """

    def __init__(self, *, root_registries: dict[str, Any] | None = None) -> None:
        self._resolutions_by_roots: dict[tuple[str, ...], dict[str, Any]] = {}
        self._hashes: dict[tuple[str, str], str | None] = {}
        self._skill_contexts: dict[
            tuple[Any, ...],
            tuple[list[dict[str, Any]], list[dict[str, Any]]],
        ] = {}
        self._shared_catalog: dict[str, dict[str, Any]] | None = None
        self._realm_rows: list[dict[str, Any]] | None = None
        self._root_registries = root_registries if root_registries is not None else {}

    def skill_context(
        self, key: tuple[Any, ...]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
        return self._skill_contexts.get(key)

    def remember_skill_context(
        self,
        key: tuple[Any, ...],
        *,
        accessible_skills: list[dict[str, Any]],
        available_skills: list[dict[str, Any]],
    ) -> None:
        self._skill_contexts[key] = (accessible_skills, available_skills)

    def shared_catalog(self) -> dict[str, dict[str, Any]]:
        """Build-scoped ``{slug: catalog_row}`` for the canonical shared skills
        root.  ``build_shared_catalog`` walks + content-hashes every shared skill;
        without this memo it re-ran once per projected persona (measured 12× per
        build, 2026-07-23).  Read-only for callers — the same dict is shared."""
        if self._shared_catalog is None:
            catalog: list[dict[str, Any]] = []
            try:
                from agent_runtime.skills import build_shared_catalog

                _, _, catalog = build_shared_catalog()
            except Exception:
                catalog = []
            self._shared_catalog = {
                str(item.get("slug") or ""): item
                for item in catalog
                if isinstance(item, dict)
            }
        return self._shared_catalog

    def realm_publish_states(self) -> list[dict[str, Any]]:
        """Build-scoped realm publish/drift rows.  ``build_realm_publish_states``
        also re-ran once per projected persona; memoize it for the build."""
        if self._realm_rows is None:
            try:
                from agent_runtime.realm_sync import build_realm_publish_states

                self._realm_rows = build_realm_publish_states()
            except Exception:
                self._realm_rows = []
        return self._realm_rows

    def resolve(self, identifiers: Iterable[str]) -> dict[str, Any]:
        from agent_runtime.skills import resolve_skills, skill_search_roots

        names = list(
            dict.fromkeys(
                str(item or "").strip() for item in identifiers if str(item or "").strip()
            )
        )
        if not names:
            return {}
        roots = skill_search_roots()
        root_key = tuple(str(root.resolve()) for root in roots)
        cached = self._resolutions_by_roots.get(root_key, {})
        if root_key not in self._resolutions_by_roots:
            names = list(dict.fromkeys([
                *names,
                *(name for item in _installed_skill_catalog() if (name := catalog_name(item))),
            ]))
        missing = [name for name in names if name not in cached]
        if missing:
            # Rebuild the root-local registry for the union.  This stays one
            # filesystem walk and keeps collision results deterministic if a
            # later persona introduces a name absent from the first subset.
            requested = list(dict.fromkeys([*cached.keys(), *missing]))
            cached = resolve_skills(
                requested,
                roots=roots,
                _root_registries=self._root_registries,
            )
            self._resolutions_by_roots[root_key] = cached
        return {name: cached[name] for name in names if name in cached}

    def content_hash(self, candidate: Any | None) -> str | None:
        if candidate is None:
            return None
        from agent_runtime.skills import skill_package_content_hash

        key = (str(candidate.skill_dir or ""), str(candidate.skill_md))
        if key not in self._hashes:
            self._hashes[key] = skill_package_content_hash(
                candidate.skill_dir, candidate.skill_md
            )
        return self._hashes[key]


def catalog_name(item: Any) -> str | None:
    """An installed skill's bare name. Upstream's catalog says ``<category>/<skill>`` for a name used twice."""
    name = item.get("name") if isinstance(item, dict) else None
    return safe_assignment_token(str(name or "").rpartition("/")[2])


def _accessible_skills_context(
    persona: Any,
    profile: str,
    *,
    instance_override_names: set[str] | None = None,
    skill_resolver: _SkillObservabilityResolver | None = None,
) -> list[dict[str, Any]]:
    """Redaction-safe list of skills accessible to this persona/profile.

    Reports skill *identity* and install/hash status (names only — never SKILL.md
    bodies). Hash-tracked harness skills surface drift; the rest are reported as
    accessible so Mission Control can distinguish the catalog from actual
    turn-level skill use.
    Falls back to the profile skills snapshot when the persona points at none.

    The persona's skills are pointers (``local/<skill>``, ``realm/<realm>/<skill>``), each resolved in the folder
    it names; a stored bare name is no pointer and is not listed.
    """
    from agent_runtime.skills import resolve_skill_pointer, skill_pointers

    pointers = skill_pointers(getattr(persona, "skills", None))[:80]
    declared = [pointer.skill for pointer in pointers]
    pointed = {pointer.skill: str(pointer) for pointer in reversed(pointers)}
    source_label = "persona_definition"
    if not declared:
        declared = _profile_snapshot_skill_names(profile)
        source_label = "profile_skills_snapshot"
    if not declared:
        return []
    tracked: set[str] = set()
    mismatched: set[str] = set()
    try:
        from agent_runtime.skills import HARNESS_SKILLS, harness_skill_hash_mismatches

        tracked = {name for name in declared if name in HARNESS_SKILLS}
        mismatched = set(harness_skill_hash_mismatches(sorted(tracked)))
    except Exception:
        pass
    from agent_runtime.skills import resolve_skills, skill_runtime_compatibility

    skills: list[dict[str, Any]] = []
    instance_override_names = instance_override_names or set()
    bounded_declared = list(dict.fromkeys(declared[:80]))
    if pointers:
        # Two pointers naming one skill are that agent's collision, as its turn's scope answers it.
        resolutions = {}
        for pointer in pointers:
            hit = resolve_skill_pointer(
                pointer, _root_registries=getattr(skill_resolver, "_root_registries", None))
            resolutions[pointer.skill] = (
                hit if pointer.skill not in resolutions
                else type(hit)(pointer.skill, "collision", (*resolutions[pointer.skill].candidates, *hit.candidates))
            )
    else:
        resolutions = (
            skill_resolver.resolve(bounded_declared)
            if skill_resolver is not None
            else resolve_skills(bounded_declared)
        )
    for name in bounded_declared:
        token = safe_assignment_token(name) or name
        resolution = resolutions.get(name)
        if resolution is None:
            continue
        selected = resolution.candidate
        compatibility = skill_runtime_compatibility(
            selected, surface="mission_chat", root_node_mode=False,
        )
        assignment_policy = (
            "instance_override"
            if token in instance_override_names
            else str(compatibility.get("load_policy") or "recommended")
        )
        if resolution.status != "resolved":
            status = resolution.status
        elif name in mismatched:
            status = "hash_mismatch"
        else:
            status = "assigned_not_loaded"
        content_hash = (
            skill_resolver.content_hash(selected)
            if skill_resolver is not None
            else _skill_candidate_content_hash(selected)
        )
        assigned_by = "persona_instance" if token in instance_override_names else source_label
        skills.append(
            {
                "name": token,
                "pointer": pointed.get(name),
                "kind": "skill",
                "status": status,
                "hash_tracked": content_hash is not None,
                "source": assigned_by,
                "assignment_source": assigned_by,
                "assignment_policy": assignment_policy,
                "load_state": "assigned_not_loaded",
                "resolution_status": resolution.status,
                "source_kind": selected.source_kind if selected else None,
                "content_hash": content_hash,
                "candidate_count": len(resolution.candidates),
                "compatibility": compatibility,
            }
        )
    return skills


# The installed-skill catalog walk parses every SKILL.md frontmatter (~1k
# YAML loads across one snapshot core, measured 2026-07-09), and the core
# asks once per persona chat session (15+ times per build). A short TTL memo
# collapses that to one walk per build. Observability rows only — never
# authority — so a skill installed/removed mid-window simply appears on the
# first read after the refresh the lapsed TTL started.
#
# STALE-WHILE-REVALIDATE (h-turn1-again). A read past the TTL answers with the
# rows it has and refreshes them on a thread of its own; only a COLD memo (no
# rows yet, or a swapped walker) walks on the caller's thread. The memo used
# to walk inline on every read past the TTL, and a chat turn reads it inside
# its write-ahead span: 2026-10-06 turns 1, 2 and 4 of one Neko chat paid
# 522 / 336 / 76 ms of ``observability_catalog_walk_ms`` before their request
# left, the one inside the TTL paid 0.
_SKILL_CATALOG_TTL_SECONDS = 15.0


#: The installed-skill catalog under the process home (``_walk_skill_catalog``), and its one
#: background refresh in flight (``refresh``, kept for a test to join; guarded by the lock).
_skill_catalog_memo: dict[str, Any] = {"at": 0.0, "rows": None, "walker": None, "refresh": None}
_catalog_refresh_lock = threading.Lock()


def _reset_skill_catalog_memo() -> None:
    _skill_catalog_memo.update(rows=None, at=0.0)


register_process_state(__name__, _reset_skill_catalog_memo, holds=("_skill_catalog_memo",))


def _resolve_skill_walker():
    try:
        return skills_walker()
    except Exception:
        return None


def _walk_skill_catalog(walker) -> list:
    """Walk the installed-skill catalog under THIS PROCESS's home, never a persona's.

    The catalog is one memo for the whole process (``_skill_catalog_memo``), but
    its walker (``tools.skills_tool.find_all_skills``) lists plugin skills, so
    it runs a whole plugin discovery under whichever home is bound at the cold
    miss. A snapshot build hits it inside a persona's readiness walk, so a cold
    build loaded every plugin twice: once under that persona's profile home and
    once under the process home for tool visibility (seen 2026-11-22 on a copy
    of the owner's namespace: 10.3 s and 14.5 s first-run discoveries, row
    RT-FU-THE-SNAPSHOT-WORKER-LOADS-EVERY-PLUGIN-TWICE-IN-ITS-FIRST-BUILD).
    Bound to the process home, the catalog the memo serves no longer depends on
    which persona happened to come first, and the two share one discovery.
    MUTATION: drop the binding and test_readiness_demand's "a cold build loads
    the plugins once" reddens.
    """

    if walker is None:
        return []
    from hermes_constants import get_process_hermes_home, reset_hermes_home_override, set_hermes_home_override

    token = set_hermes_home_override(get_process_hermes_home())
    try:
        installed = walker()
    except Exception:
        return []
    finally:
        reset_hermes_home_override(token)
    return installed if isinstance(installed, list) else []


def _refresh_skill_catalog(walker, stale_rows: list) -> None:
    """Walk the catalog off the reader's thread and replace ``stale_rows``.

    Writes only over the rows it was started to replace: a memo reset (a test's
    hygiene fixture) or a synchronous walk that landed first wins, and this
    walk's rows are dropped rather than written over newer ones.
    """

    try:
        _replace_catalog_rows(walker, stale_rows)
    finally:
        with _catalog_refresh_lock:
            _skill_catalog_memo["refresh"] = None


def _replace_catalog_rows(walker, stale_rows: list) -> bool:
    """Walk now, on this thread, and write the rows over ``stale_rows`` only; True when written."""

    started = time.monotonic()
    rows = _walk_skill_catalog(walker)
    if _skill_catalog_memo["rows"] is stale_rows and _skill_catalog_memo["walker"] is walker:
        _skill_catalog_memo["rows"] = rows
        _skill_catalog_memo["at"] = started
        return True
    return False


def _schedule_skill_catalog_refresh(walker, stale_rows: list) -> None:
    """Start the one background refresh, unless one is already running.

    The thread runs in a COPY of the reader's context, so the walk sees the
    same context-local profile binding a synchronous walk on the reader's
    thread would have seen.
    """

    with _catalog_refresh_lock:
        if _skill_catalog_memo["refresh"] is not None:
            return
        thread = threading.Thread(
            target=contextvars.copy_context().run,
            args=(_refresh_skill_catalog, walker, stale_rows),
            name="skill-catalog-refresh",
            daemon=True,
        )
        _skill_catalog_memo["refresh"] = thread
    try:
        thread.start()
    except Exception:
        with _catalog_refresh_lock:
            _skill_catalog_memo["refresh"] = None


def _installed_skill_catalog() -> list:
    """Memo keyed on BOTH the TTL and the walker's identity: a monkeypatched
    or hot-reloaded `skills_tool.find_all_skills` invalidates the memo
    immediately instead of being masked for a TTL window. Past the TTL it
    answers stale and refreshes off-thread (see the block comment above)."""

    walker = _resolve_skill_walker()
    now = time.monotonic()
    rows = _skill_catalog_memo["rows"]
    if rows is not None and _skill_catalog_memo["walker"] is walker:
        if now - _skill_catalog_memo["at"] >= _SKILL_CATALOG_TTL_SECONDS:
            # MUTATION: answer without the refresh and a skill installed later never shows.
            _schedule_skill_catalog_refresh(walker, rows)
        return rows
    rows = _walk_skill_catalog(walker)
    _skill_catalog_memo["rows"] = rows
    _skill_catalog_memo["at"] = now
    _skill_catalog_memo["walker"] = walker
    return rows


def _skill_candidate_content_hash(candidate: Any | None) -> str | None:
    if candidate is None:
        return None
    from agent_runtime.skills import skill_package_content_hash

    return skill_package_content_hash(candidate.skill_dir, candidate.skill_md)
