"""The bounds a child agent's returned summary and refs are cut to."""

from __future__ import annotations

from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "stores"
__all__ = ["REF_LIMIT", "REF_TEXT_LIMIT", "SUMMARY_LIMIT", "bounded_refs"]

#: A returned summary's bound, and how many refs of what length a return carries.
SUMMARY_LIMIT = 1200
REF_LIMIT = 8
REF_TEXT_LIMIT = 120


def bounded_refs(values: list[str]) -> list[str]:
    """At most :data:`REF_LIMIT` distinct refs, each bounded to :data:`REF_TEXT_LIMIT` characters."""
    refs: list[str] = []
    for value in values:
        safe = safe_assignment_text(value, limit=REF_TEXT_LIMIT)
        if safe and safe not in refs:
            refs.append(safe)
        if len(refs) >= REF_LIMIT:
            break
    return refs

