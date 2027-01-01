"""Opening the operator-visible chat store for a declared READ or WRITE, and whether one exists.

Separate because acquisition is its own job: the scope says which ``state.db``,
this module opens it (read-only attach or writer), probes an absent or
schema-less store, and runs the writer-only retired-scratch purge at each writer open.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions.chat_scope_model import ChatSessionScope
from agent_runtime.chats.sessions.chat_session_policy import CANONICAL_SESSION_PERSISTENCE_ATTR
from agent_runtime.chats.sessions import chat_session_scope as _scope
from agent_runtime.upstream_doors import session_db_read_all

__layer__ = "stores"

logger = logging.getLogger(__name__)

__all__ = [
    "SessionDbAccess",
    "chat_session_db_path",
    "chat_session_db_read_scope",
    "chat_session_store_exists",
    "chat_store_reader",
    "open_chat_session_db",
]


def chat_session_db_path() -> Path:
    """The resolved chat ``state.db`` path, WITHOUT opening or creating it.

    Fingerprint lanes want the path, not a database handle: acquiring a
    writer to look up its path opened (and could create) a file on every
    poll.
    """

    return _scope.resolve_process_chat_scope().db_path


class SessionDbAccess(str, Enum):
    """What a caller is about to do with the chat store — declared, never inferred."""

    READ = "read"
    WRITE = "write"


def open_chat_session_db(
    scope: ChatSessionScope | None = None, *, access: SessionDbAccess, lifetime: ExitStack | None = None,
    plain: bool = False,
) -> Any | None:
    """Open the operator-visible chat store for ``access``; ``None`` when unavailable.

    Every caller declares READ or WRITE; there is no default, so an acquisition
    cannot be a write by omission. Callers that must fail loudly wrap the
    ``None`` in their own typed error — the acquisition is shared, the failure
    posture is not.

    READ requires the owning ExitStack. It attaches an EXISTING store with upstream's ``mode=ro`` (no schema init,
    no data migration, no scratch purge) and answers ``None`` for an ABSENT one
    — a read never creates the store, and a file a writer created but has not
    yet given its ``sessions`` table counts as absent. A writer open is not a read: upstream
    ``_run_data_migrations`` stamps ``fts_storage_version`` on a fresh
    database's second writer open, so a build that opened a writer moved
    ``state.db``'s mtime under the stream watchdog (runtime-queue, lane W3-C
    verdict). A read caller that needs "absent" apart from "failed" asks
    :func:`chat_session_store_exists`; the projection accounts a bound session
    in an absent store as :data:`SESSION_DB_ABSENT`. ``plain``: no search, at half the cost
    (``upstream_doors.plain_reader``).

    WRITE opens a writer, creating the store when it is absent, and runs the
    retired-scratch purge.
    """

    resolved = scope or _scope.resolve_process_chat_scope()
    if resolved.refusal is not None:
        # A refused scope (a per-profile home that is gone) opens nothing — a
        # WRITE here would create the store in a directory the record names
        # and nothing else does, a READ would answer from no store.
        return None
    read = SessionDbAccess(access) is SessionDbAccess.READ
    if read:
        if lifetime is None:
            raise TypeError("a chat reader requires an owning ExitStack")
        if not _is_file(resolved.db_path):
            return None
        from agent_runtime.upstream_doors import plain_chat_store

        # Transfer only a successfully attached reader. A failed ready() also
        # releases the backend, even if the caller keeps its stack for other heads.
        with ExitStack() as opening:
            try:
                db = opening.enter_context(plain_chat_store(resolved.db_path) if plain else chat_store_reader(resolved.head_home))
                db.ready()
                if not session_db_read_all(db, _SESSIONS_TABLE):
                    return None
            except Exception:
                logger.debug("chat reader unavailable", exc_info=True)
                return None
            setattr(db, CANONICAL_SESSION_PERSISTENCE_ATTR, True)
            lifetime.enter_context(opening.pop_all())
            return db
    try:
        return open_head_writer(resolved)
    except Exception:
        logger.debug("chat writer unavailable", exc_info=True)
        return None


@contextmanager
def chat_store_reader(home: Path) -> Iterator[Any]:
    """The chat store of the profile at *home*, for reading, which must exist. Where this process runs that profile's
    chats, it is read through the one they hold open: a turn asks ten times and more, and each open cost as much as a
    hundred reads. Anywhere else one is opened and closed."""
    from agent_runtime.observability import work_step
    from agent_runtime.store import running_chat_store
    from agent_runtime.upstream_doors import read_through
    from persistence_assembly import open_persistence_reader

    held = running_chat_store(home)
    # MUTATION: pass the held one on and test_a_running_store_is_read_through's reader closes the chats' own.
    if held is not None and (reader := read_through(held)) is not None:
        yield reader
        return
    with ExitStack() as opened:
        with work_step("chat store opened"):
            db = opened.enter_context(open_persistence_reader(home))
            db.ready()
        yield db


def open_head_writer(scope: ChatSessionScope):
    """Own one reference to the chosen profile, ready before publication or generation checks."""
    from persistence_assembly import open_persistence, profile_scope

    if scope.refusal is not None:
        raise RuntimeError(scope.refusal)
    writer = open_persistence(profile_scope(home=scope.head_home), eager=True)
    setattr(writer, CANONICAL_SESSION_PERSISTENCE_ATTR, True)
    return writer


@contextmanager
def chat_session_db_read_scope(scope: ChatSessionScope | None = None, *, plain: bool = False):
    """Borrow an existing chat head until scope exit. An unavailable head yields None."""
    lifetime = ExitStack()
    try:
        yield open_chat_session_db(scope, access=SessionDbAccess.READ, lifetime=lifetime, plain=plain)
    finally:
        try:
            lifetime.close()
        except Exception:
            logger.debug("closing the chat reader failed", exc_info=True)


def chat_session_store_exists(scope: ChatSessionScope | None = None) -> bool:
    """Is there a chat store at all? Tells a READ's ``None`` for "absent" from "failed"."""

    return _store_exists((scope or _scope.resolve_process_chat_scope()).db_path)


def _store_exists(db_path: Any) -> bool:
    """A store is there when its file is AND a writer has given it the ``sessions`` table.

    A writer creates the file before its schema: a fresh serve's first list read
    landed between the two and failed "no such table: sessions"
    (RT-CONVERSATION-LIST-FRESH-STORE-NO-SESSIONS-TABLE). A schema-less file holds
    no conversation, so every READ answers it like an absent store.
    """
    return _is_file(db_path) and _has_sessions_table(Path(db_path))


def _is_file(db_path: Any) -> bool:
    try:
        return Path(db_path).is_file()
    except (OSError, TypeError, ValueError):
        return False


_SESSIONS_TABLE = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"


def _has_sessions_table(db_path: Path) -> bool:
    """Read-only probe; a probe that cannot answer (busy, unreadable) says yes and the open decides."""
    import sqlite3

    from sqlite_support import read_only_db_uri

    try:
        conn = sqlite3.connect(read_only_db_uri(db_path), uri=True, timeout=1.0)
    except sqlite3.Error:
        return True
    try:
        found = conn.execute(_SESSIONS_TABLE).fetchone()
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    return found is not None
