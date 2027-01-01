"""Whether a persona's skills resolve here: one resolution row per skill pointer, the missing ids and the hash halves."""

from __future__ import annotations

import os
from typing import Any

from agent_runtime.skills import SKILL_HASH_MISMATCH, harness_skill_hash_states, skill_pointers

__layer__ = "stores"

__all__ = ["local_skill_names", "missing_skill_ids", "resolve_skill_names", "skill_hash_split", "skill_ids_with_status"]


def local_skill_names(persona) -> list[str]:
    """The skill names ``persona``'s pointers name in this machine's shared folder (``local/<skill>``)."""
    return [pointer.skill for pointer in skill_pointers(persona.skills) if pointer.realm_id is None]


def skill_hash_split(skills: list[str]) -> tuple[list[str], list[str]]:
    """The persona's canonical skills, split into ``differs`` and ``never read``.

    ONE walk for both halves — the read is a content hash over every package, so
    asking twice would double the most expensive term in the readiness walk
    (770 ms cold; see the memo refusal in profile_readiness).
    """

    states = harness_skill_hash_states(skills)
    return (
        [state.skill for state in states if state.state == SKILL_HASH_MISMATCH],
        [state.skill for state in states if not state.compared],
    )


def skill_ids_with_status(skill_resolutions: list[dict[str, Any]], status: str) -> list[str]:
    return [row["skill_id"] for row in skill_resolutions if row["status"] == status]


def resolve_skill_names(
    skill_names: list[str], *, skill_resolver=None
) -> list[dict[str, Any]]:
    """One resolution row per skill pointer, each resolved in the folder it names.

    A stored bare name is no pointer and is not checked. A caller's resolver shares its per-root
    registry map, one walk per folder."""
    from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS, get_shared_skills_dir
    from agent_runtime.skills import resolve_skill_pointer
    from hermes_constants import get_skills_dir
    from agent_runtime.vocabulary import read_once

    pointers = skill_pointers(skill_names)
    if not pointers:
        return []
    registries = getattr(skill_resolver, "_root_registries", None)

    def row(pointer) -> dict[str, Any]:
        canonical = pointer.skill if pointer.realm_id is None and pointer.skill in CANONICAL_SHARED_SKILL_IDS else None
        return _skill_resolution_row(str(pointer), resolve_skill_pointer(pointer, _root_registries=registries), canonical,
                                     skill_resolver)

    # A pointer's folder is the install's or a realm's, never the agent's own; only what kind of folder it is asks the
    # bound profile, whose own skills folder may be a link to it.
    # MUTATION: leave the kind out and test_a_profile_whose_skills_are_the_shared_ones_says_so reddens.
    shared = str(get_shared_skills_dir())
    real = read_once(("real path", shared), lambda: os.path.realpath(os.path.expanduser(shared)))
    where = shared, os.path.realpath(get_skills_dir()) == real
    return [dict(read_once(("skill row", pointer, *where), lambda pointer=pointer: row(pointer))) for pointer in pointers]


def _package_hash(candidate, skill_resolver) -> str | None:
    """A resolved package's content hash, through the caller's resolver when it has one."""
    from agent_runtime.skills import skill_package_content_hash

    if skill_resolver is not None:
        return skill_resolver.content_hash(candidate)
    return skill_package_content_hash(candidate.skill_dir, candidate.skill_md)


def _skill_resolution_row(skill_id: str, resolution, canonical_skill: str | None, skill_resolver) -> dict[str, Any]:
    from agent_runtime.skills import shipped_harness_skill_hash, skill_runtime_compatibility

    selected = resolution.candidates[0] if len(resolution.candidates) == 1 else None
    standard = skill_runtime_compatibility(selected, surface="mission_chat", root_node_mode=False)
    root_node = skill_runtime_compatibility(selected, surface="mission_worker", root_node_mode=True)
    installed_hash = _package_hash(selected, skill_resolver) if selected else None
    expected_hash = shipped_harness_skill_hash(canonical_skill) if canonical_skill is not None else None
    candidates = [
        {"source_kind": candidate.source_kind, "content_hash": _package_hash(candidate, skill_resolver)}
        for candidate in resolution.candidates
    ]
    return {
        "skill_id": skill_id,
        "status": resolution.status,
        "source_kind": selected.source_kind if selected else None,
        "content_hash": installed_hash,
        "installed_hash": installed_hash,
        "expected_hash": expected_hash,
        "hash_matches_expected": (
            installed_hash == expected_hash if expected_hash is not None and installed_hash is not None else None
        ),
        "loadable": bool(
            resolution.status == "resolved" and (standard.get("compatible") or root_node.get("compatible"))
        ),
        "loadability": {"mission_chat": standard, "root_node": root_node},
        "candidate_count": len(resolution.candidates),
        "candidates": candidates,
    }


def missing_skill_ids(skill_resolutions: list[dict[str, Any]]) -> list[str]:
    """Missing-skill ids derived from already-resolved rows.

    Single source of truth for "missing" (the resolver's ``status == 'missing'``)
    so ``profile_readiness_for_persona`` derives the missing set from the rows it
    already computed instead of walking the resolver a second time.
    """

    return skill_ids_with_status(skill_resolutions, "missing")


# S54 removed ``_missing_skill_names``, a compatibility wrapper over
# ``missing_skill_ids(resolve_skill_names(...))``. Re-verified dead AFTER item
# 10 (d89059dd7) landed in this file: that commit did not touch it, and the
# canonical resolver pair it wrapped is what readiness actually calls.
