"""May a guard refuse on a chat store's silence: the canonical-persistence predicate behind the unknown/foreign
session guards, a policy over a store someone else opened."""

from __future__ import annotations

from typing import Any

__layer__ = "policy"

__all__ = [
    "CANONICAL_SESSION_PERSISTENCE_ATTR",
    "is_canonical_session_persistence",
]

# The authority belongs to the particular chat handle, never its shared backend.
CANONICAL_SESSION_PERSISTENCE_ATTR = "__hermes_canonical_session_persistence__"


def is_canonical_session_persistence(session_db: Any) -> bool:
    """Only an explicitly designated chat head can establish absence or ownership.

    A workspace fold, an unrelated handle on the same file and a partial double
    have no such authority. Requiring literal True also excludes dynamic mocks.
    """
    return getattr(session_db, CANONICAL_SESSION_PERSISTENCE_ATTR, False) is True

