"""Skill lists hoisted out of a built row to content-addressed refs.

Separate because it is pure shaping over a built row.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from agent_runtime.vocabulary import to_jsonable
from .spans import PROMPT_OBSERVABILITY_TIMINGS_KEY

__layer__ = "policy"
__all__ = [
    "HOISTED_SKILL_LIST_FIELDS",
    "SKILLS_REF_HASH_LEN",
    "_evict_builder_timings",
    "_hoist_skills_catalogs",
    "_skills_list_content_hash",
]


# The skills catalog is a GLOBAL (one installed catalog per config; one accessible set per persona): a row names
# each list by its content hash (``available_skills_ref`` / ``accessible_skills_ref``), and the body is fetched once
# by that hash (``runtime.skills.catalog``).

#: Length of the content-hash refs (sha256 prefix). Short enough to be cheap on
#: every row, wide enough that a collision across a frame's skill lists is
#: astronomically unlikely.
SKILLS_REF_HASH_LEN = 16


#: The inline per-row skill-list fields hoisted out of each ``chat_contexts``
#: row in the default (hoisted) shape. ``skills_catalog`` aliases
#: ``available_skills`` and ``skills`` aliases ``accessible_skills`` — all four
#: leave the row; the two canonical lists are recoverable by resolving the two
#: refs against ``skills_catalogs``.
HOISTED_SKILL_LIST_FIELDS = (
    "available_skills",
    "skills_catalog",
    "accessible_skills",
    "skills",
)


def _skills_list_content_hash(rows: Any) -> str:
    """Stable content hash of a skill list (compact, sorted, non-ASCII-safe).

    Byte-identical lists hash to the same ref, so the global installed catalog
    (identical on every row) and any two personas sharing an accessible set map
    to one stored blob."""

    payload = json.dumps(
        to_jsonable(rows),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:SKILLS_REF_HASH_LEN]


def _hoist_skills_catalogs(
    chat_contexts: list[dict[str, Any]], catalogs: dict[str, Any]
) -> None:
    """Replace each row's inline skill lists with content-hash refs into
    ``catalogs`` (stored once). Mutates ``chat_contexts`` and ``catalogs`` in
    place. A row missing a list simply carries no ref for it — never a fake
    empty catalog (an absent ref resolves to nothing, honestly)."""

    for row in chat_contexts:
        if not isinstance(row, dict):
            continue
        available = row.get("available_skills")
        if isinstance(available, list):
            ref = _skills_list_content_hash(available)
            catalogs.setdefault(ref, available)
            row["available_skills_ref"] = ref
        accessible = row.get("accessible_skills")
        if isinstance(accessible, list):
            ref = _skills_list_content_hash(accessible)
            catalogs.setdefault(ref, accessible)
            row["accessible_skills_ref"] = ref
        for field in HOISTED_SKILL_LIST_FIELDS:
            row.pop(field, None)


def _evict_builder_timings(chat_contexts: list[dict[str, Any]]) -> None:
    """Drop the builder's own sub-spans (:data:`PROMPT_OBSERVABILITY_TIMINGS_KEY`), in place: the turn handler's
    receipt, and a wall-clock value no reader may see."""

    for row in chat_contexts:
        if isinstance(row, dict):
            row.pop(PROMPT_OBSERVABILITY_TIMINGS_KEY, None)
