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

# The authority belongs to the particular chat handle, never its shared backend.
CANONICAL_SESSION_PERSISTENCE_ATTR = "__hermes_canonical_session_persistence__"


def is_canonical_session_persistence(session_db: Any) -> bool:
    """Only an explicitly designated chat head can establish absence or ownership.

    A workspace fold, an unrelated handle on the same file and a partial double
    have no such authority. Requiring literal True also excludes dynamic mocks.
    """
    return getattr(session_db, CANONICAL_SESSION_PERSISTENCE_ATTR, False) is True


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
