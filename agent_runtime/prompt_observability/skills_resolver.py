"""Which skills a persona can reach: the resolver, the accessible set, the installed catalog memo.

Separate because it walks the skill roots on disk (the build's costliest read)
behind one TTL memo.
"""

from __future__ import annotations

import contextvars
import functools
import json
import threading
import time
from typing import Any, Iterable

from agent_runtime.chat_turn import idle_turn_keeper
from agent_runtime.vocabulary import register_process_state
from agent_runtime.upstream_doors import skills_walker
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.skills import TurnRootRegistries, queue_after_request_sent
from .context_budget import _profile_snapshot_skill_names
from .spans import _SPAN_CATALOG_WALK, _SPAN_SHARED_CATALOG, _accumulate_span, _note_catalog_walk

__layer__ = "stores"
__all__ = [
    "_SkillObservabilityResolver",
    "_accessible_skills_context",
    "_installed_skill_catalog",
    "_persona_skill_assignment_removals",
    "_skill_candidate_content_hash",
    "warm_skill_catalog",
]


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
            tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]],
        ] = {}
        self._shared_catalog: dict[str, dict[str, Any]] | None = None
        self._realm_rows: list[dict[str, Any]] | None = None
        self._root_registries = root_registries if root_registries is not None else {}
        self.preparation_epoch = (root_registries.preparation_epoch
                                  if isinstance(root_registries, TurnRootRegistries) else None)

    def skill_context(
        self, key: tuple[Any, ...]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]] | None:
        return self._skill_contexts.get(key)

    def remember_skill_context(
        self,
        key: tuple[Any, ...],
        *,
        accessible_skills: list[dict[str, Any]],
        available_skills: list[dict[str, Any]],
        assignment_removals: list[str],
    ) -> None:
        self._skill_contexts[key] = (
            accessible_skills,
            available_skills,
            assignment_removals,
        )

    def shared_catalog(self) -> dict[str, dict[str, Any]]:
        """Build-scoped ``{slug: catalog_row}`` for the canonical shared skills
        root.  ``build_shared_catalog`` walks + content-hashes every shared skill;
        without this memo it re-ran once per projected persona (measured 12× per
        build, 2026-07-23).  Read-only for callers — the same dict is shared."""
        if self._shared_catalog is None and isinstance(self._root_registries, TurnRootRegistries):
            # h-warm-phases: a turn reads the process memo and rebuilds it after its request_sent.
            self._shared_catalog = _turn_shared_catalog()
        if self._shared_catalog is None:
            catalog: list[dict[str, Any]] = []
            # Stage 6 item 2: the content-hash walk, billed where it runs. On a
            # TURN this memo never hits — the turn lane constructs a fresh
            # resolver per call — so this span is the whole of it every time,
            # which is the fact §0.3 measured at 336 ms cold and Stage 8 fixes.
            with _accumulate_span(_SPAN_SHARED_CATALOG):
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
                from agent_runtime.realms import build_realm_publish_states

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
                *(
                    safe_assignment_token(item.get("name"))
                    for item in _installed_skill_catalog()
                    if isinstance(item, dict)
                    and safe_assignment_token(item.get("name"))
                ),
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


def _accessible_skills_context(
    persona: Any,
    profile: str,
    *,
    loaded_skill_names: set[str] | None = None,
    queued_skill_names: set[str] | None = None,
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
    pointer_texts = {pointer.skill: str(pointer) for pointer in pointers}
    source_label = "persona_definition"
    if not declared:
        declared = _profile_snapshot_skill_names(profile)
        source_label = "profile_skills_snapshot"
    if not declared:
        return []
    explicit_additions: set[str] = set()
    try:
        from agent_runtime.store import load_agent_runtime_config

        cfg = load_agent_runtime_config()
        overrides = (getattr(cfg, "personas", {}) or {}).get(
            str(getattr(persona, "id", "")), {}
        )
        if isinstance(overrides, dict):
            raw_additions = overrides.get("skills") or []
            if isinstance(raw_additions, str):
                try:
                    decoded = json.loads(raw_additions)
                    raw_additions = decoded if isinstance(decoded, list) else [raw_additions]
                except Exception:
                    raw_additions = [raw_additions]
            explicit_additions = {str(item).strip() for item in raw_additions}
    except Exception:
        pass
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
    loaded_skill_names = loaded_skill_names or set()
    queued_skill_names = queued_skill_names or set()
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
            preparation_epoch=(getattr(skill_resolver, "preparation_epoch", None)),
        )
        assignment_policy = (
            "instance_override"
            if token in instance_override_names
            else "explicit_addition"
            if pointer_texts.get(name, name) in explicit_additions
            else str(compatibility.get("load_policy") or "recommended")
        )
        load_state = (
            "loaded_this_turn"
            if token in loaded_skill_names
            else "queued_next_turn"
            if token in queued_skill_names
            else "assigned_not_loaded"
        )
        if resolution.status != "resolved":
            status = resolution.status
        elif name in mismatched:
            status = "hash_mismatch"
        else:
            status = load_state
        content_hash = (
            skill_resolver.content_hash(selected)
            if skill_resolver is not None
            else _skill_candidate_content_hash(selected)
        )
        skills.append(
            {
                "name": token,
                "kind": "skill",
                "status": status,
                "hash_tracked": content_hash is not None,
                "source": (
                    "persona_instance" if token in instance_override_names else source_label
                ),
                "assignment_source": (
                    "persona_instance" if token in instance_override_names else source_label
                ),
                "assignment_policy": assignment_policy,
                "load_state": load_state,
                "resolution_status": resolution.status,
                "source_kind": selected.source_kind if selected else None,
                "content_hash": content_hash,
                "candidate_count": len(resolution.candidates),
                "compatibility": compatibility,
            }
        )
    return skills


def _persona_skill_assignment_removals(persona: Any) -> list[str]:
    try:
        from agent_runtime.store import load_agent_runtime_config

        cfg = load_agent_runtime_config()
        overrides = (getattr(cfg, "personas", {}) or {}).get(
            str(getattr(persona, "id", "")), {}
        )
        raw = overrides.get("skills_remove") if isinstance(overrides, dict) else []
        if isinstance(raw, str):
            try:
                decoded = json.loads(raw)
                raw = decoded if isinstance(decoded, list) else [raw]
            except Exception:
                raw = [raw]
        return sorted(
            {
                safe_assignment_token(item)
                for item in raw or []
                if safe_assignment_token(item)
            }
        )
    except Exception:
        return []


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
#
# h-idle-turn: a refresh started at a read INSIDE a turn's anchor -> request_sent window ran beside
# that turn (the first turn after an idle pause: the walk held the GIL through turn_context_built).
# Such a read queues the refresh to the turn's request_sent instead, and between turns the idle
# keeper (``agent_runtime.chat_turn.warmup.idle_turn_keeper``) re-walks the memo before it lapses.
_SKILL_CATALOG_TTL_SECONDS = 15.0


class _SharedCatalogMemo:
    """h-warm-phases: the turn lane's shared-catalog rows, keyed by shared skills root.

    A turn built them inline (a listing, a frontmatter parse and a stat per file of every shared
    skill: 40-80 ms a turn on the operator's 186-directory root) for its observability row -- a
    record, not part of the request. A turn now reads this memo and rebuilds it after its
    ``request_sent`` (``agent_runtime.skills.root_freshness``); only a cold root builds inline.

    Keyed by root, not by profile, on purpose: ``get_shared_skills_dir`` resolves the one
    ``<root>/shared/skills`` every profile under a Hermes root shares, so the profiles of one root
    read one entry and another root (or a ``HERMES_SHARED_SKILLS`` override) gets its own. It
    outlives the turn (the next turn reads it), so no turn object can own it; the reset below is
    its declared end.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: dict[str, dict[str, dict[str, Any]]] = {}

    def rows_for(self, root: str) -> dict[str, dict[str, Any]] | None:
        with self._lock:
            return self._rows.get(root)

    def rebuild(self, root: str) -> dict[str, dict[str, Any]]:
        rows = _SkillObservabilityResolver().shared_catalog()
        with self._lock:
            self._rows[root] = rows
        return rows

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()


_SHARED_CATALOGS = _SharedCatalogMemo()


def _turn_shared_catalog() -> dict[str, dict[str, Any]] | None:
    """The memo's rows for this home's shared root (refresh queued), else a build; None to build as before."""

    try:
        from agent_runtime.install_roots import get_shared_skills_dir

        root = get_shared_skills_dir()
    except Exception:
        return None
    if root is None:
        return None
    key = str(root)
    rows = _SHARED_CATALOGS.rows_for(key)
    if rows is None:
        return _SHARED_CATALOGS.rebuild(key)
    queue_after_request_sent(f"shared_catalog:{key}", functools.partial(_SHARED_CATALOGS.rebuild, key))
    return rows


#: The installed-skill catalog under the process home (``_walk_skill_catalog``), and its one
#: background refresh in flight (``refresh``, kept for a test to join; guarded by the lock).
_skill_catalog_memo: dict[str, Any] = {"at": 0.0, "rows": None, "walker": None, "refresh": None}
_catalog_refresh_lock = threading.Lock()


def _reset_skill_catalog_memo() -> None:
    _skill_catalog_memo.update(rows=None, at=0.0)
    _SHARED_CATALOGS.clear()


register_process_state(__name__, _reset_skill_catalog_memo, holds=("_skill_catalog_memo", "_SHARED_CATALOGS"))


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


def _idle_refresh_skill_catalog() -> bool:
    """h-idle-turn: the idle keeper's refresh -- rebuild a warm memo that would lapse before its next tick."""

    walker = _resolve_skill_walker()
    rows = _skill_catalog_memo["rows"]
    if rows is None or _skill_catalog_memo["walker"] is not walker:
        return False  # cold: the next reader walks, as before
    lapse_after = max(0.0, _SKILL_CATALOG_TTL_SECONDS - idle_turn_keeper.KEEPER_INTERVAL_SECONDS)
    if time.monotonic() - _skill_catalog_memo["at"] < lapse_after:
        return False
    return _replace_catalog_rows(walker, rows)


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
        idle_turn_keeper.register_refresh(
            "skill_catalog", functools.partial(contextvars.copy_context().run, _idle_refresh_skill_catalog))
        if now - _skill_catalog_memo["at"] >= _SKILL_CATALOG_TTL_SECONDS:
            if idle_turn_keeper.turn_window_open():
                # h-idle-turn: a walk started here ran beside the turn (it held the GIL through
                # ``turn_context_built``); the turn's ``request_sent`` starts it instead.
                queue_after_request_sent("skill_catalog", functools.partial(_replace_catalog_rows, walker, rows))
            else:
                _schedule_skill_catalog_refresh(walker, rows)
        return rows
    # A COLD miss. Timed here rather than at the call sites because there are
    # three of them and only one of them is in this module's turn-lane builder
    # — see the Stage 6 note at the top of this file.
    _note_catalog_walk()
    with _accumulate_span(_SPAN_CATALOG_WALK):
        rows = _walk_skill_catalog(walker)
    _skill_catalog_memo["rows"] = rows
    _skill_catalog_memo["at"] = now
    _skill_catalog_memo["walker"] = walker
    return rows


def warm_skill_catalog(_agent: Any = None) -> None:
    """Fill the process-wide skill-catalog memo the turn's observability row reads (h-send-window).

    A first-turn warm-up step (``(name, step(agent))``): the harness composer hands it to
    chat-turn's prewarm, which may not import this feature.
    """

    _installed_skill_catalog()


def _skill_candidate_content_hash(candidate: Any | None) -> str | None:
    if candidate is None:
        return None
    from agent_runtime.skills import skill_package_content_hash

    return skill_package_content_hash(candidate.skill_dir, candidate.skill_md)
