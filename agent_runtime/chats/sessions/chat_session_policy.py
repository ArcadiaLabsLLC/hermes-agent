"""Two read-policy answers on a chat store: may a guard refuse on its silence, may a read take the ambient guess.

Separate because both are policy over a store someone else opened: the
canonical-persistence predicate behind the unknown/foreign session guards, and
the operator's opt-in for reads that resolve the degraded ``AMBIENT_HOME`` rung.
"""

from __future__ import annotations

import os
from typing import Any

__layer__ = "policy"

__all__ = [
    "AMBIENT_CHAT_READS_ENV",
    "CANONICAL_SESSION_PERSISTENCE_ATTR",
    "ambient_chat_reads_allowed",
    "is_canonical_session_persistence",
]

#: The opt-in marker a NON-``hermes_state`` object sets to declare that it is
#: real, queryable chat persistence. See
#: :func:`is_canonical_session_persistence` for why it is opt-in and not opt-out.
CANONICAL_SESSION_PERSISTENCE_ATTR = "__hermes_canonical_session_persistence__"


def is_canonical_session_persistence(session_db: Any) -> bool:
    """Is *session_db* real chat persistence whose SILENCE is a fact?

    The one predicate behind the ``unknown_chat_session`` and
    ``foreign_chat_session`` guards. Those guards refuse a turn because a session
    id names no row, so they may only run against a store where "no row" MEANS
    "no such session". Against a stub, a partial double, or anything that merely
    resembles the interface, the same silence means "this object cannot answer" —
    and refusing on it would reject legitimate sessions for a reason nobody
    actually checked.

    Why a predicate and not four inline ``__module__`` comparisons: the sniff was
    hand-spelled at each guard, so "may I refuse on this store?" had four answers
    free to drift apart, and there was no seam a caller could opt into. A double
    that needed the production guard exercised had to SPOOF
    ``__module__ = "hermes_state"`` — claiming to be a module it is not, in order
    to be believed. A test asset lying about its identity to reach behavior is
    the shape that makes a guard untestable honestly.

    Two ways to be canonical, in this order:

    1. **The opt-in marker.** Any object may set
       ``__hermes_canonical_session_persistence__ = True`` to declare that it
       backs the full session surface these guards interrogate. A double then
       says so under its own name instead of impersonating a module.
    2. **The module fallback, for the real store only.** ``hermes_state`` is
       UPSTREAM in this fork and cannot be edited to carry the marker, so this
       is not legacy tolerance — it is the fork boundary. It stays narrow: the
       class's defining module, nothing inferred by duck-typing.

    An unmarked object is NOT canonical, deliberately. Defaulting the other way
    would quietly make every stub in the codebase eligible to have turns refused
    against it, and that failure arrives as a wrongly-rejected send rather than
    as a loud one.
    """

    if session_db is None:
        return False
    if bool(getattr(session_db, CANONICAL_SESSION_PERSISTENCE_ATTR, False)):
        return True
    return getattr(type(session_db), "__module__", "") == "hermes_state"


#: Escape hatch for a deliberately single-root, serve-less setup: chat READS
#: that would resolve the degraded AMBIENT_HOME rung are refused by default
#: (see ``persona_chat_history.persona_chat_session_messages``), because an
#: ambient read answers from whichever ``state.db`` the process happens to
#: resolve — the well-formed-empty class of the 2026-08-12 incident. An
#: operator whose runtime genuinely lives at the platform default (no serve,
#: no anchor, no pointer) can accept the guess explicitly.
AMBIENT_CHAT_READS_ENV = "HERMES_ALLOW_AMBIENT_CHAT_READS"

_TRUTHY = frozenset({"1", "true", "yes", "on", "allow"})


def ambient_chat_reads_allowed(env: Any = None) -> bool:
    source = os.environ if env is None else env
    return str(source.get(AMBIENT_CHAT_READS_ENV) or "").strip().lower() in _TRUTHY
