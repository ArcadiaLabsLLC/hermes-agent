"""Opening the operator-visible chat ``SessionDB`` for a declared READ or WRITE, and whether one exists.

Separate because acquisition is its own job: the scope says which ``state.db``,
this module opens it (read-only attach or writer), probes an absent or
schema-less store, and runs the writer-only retired-scratch purge once per DB.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions.chat_scope_model import ChatSessionScope
from agent_runtime.chats.sessions import chat_session_scope as _scope

__layer__ = "stores"

logger = logging.getLogger(__name__)

__all__ = [
    "SESSION_DB_ABSENT",
    "SessionDbAccess",
    "chat_session_db_path",
    "chat_session_db_read_scope",
    "chat_session_store_exists",
    "open_chat_session_db",
    "prepare_chat_session_writer",
]


def chat_session_db_path() -> Path:
    """The resolved chat ``state.db`` path, WITHOUT opening or creating it.

    Fingerprint lanes want the path, not a database handle: constructing a
    ``SessionDB`` to read ``.db_path`` opened (and could create) a file on every
    poll.
    """

    return _scope.resolve_process_chat_scope().db_path


class SessionDbAccess(str, Enum):
    """What a caller is about to do with the chat ``SessionDB`` — declared, never inferred."""

    READ = "read"
    WRITE = "write"


#: The projection drop for a session bound to an instance while the chat store
#: does not exist at all. Anomalous (the binding names a transcript nobody has),
#: and distinct from ``session_not_in_db`` (the store exists, the row does not).
SESSION_DB_ABSENT = "session_db_absent"


def open_chat_session_db(
    scope: ChatSessionScope | None = None, *, access: SessionDbAccess
) -> Any | None:
    """Open the operator-visible chat ``SessionDB`` for ``access``; ``None`` when unavailable.

    Every caller declares READ or WRITE; there is no default, so an acquisition
    cannot be a write by omission. Callers that must fail loudly wrap the
    ``None`` in their own typed error — the acquisition is shared, the failure
    posture is not.

    READ attaches an EXISTING store with upstream's ``mode=ro`` (no schema init,
    no data migration, no scratch purge) and answers ``None`` for an ABSENT one
    — a read never creates the store, and a file a writer created but has not
    yet given its ``sessions`` table counts as absent. A writer open is not a read: upstream
    ``_run_data_migrations`` stamps ``fts_storage_version`` on a fresh
    database's second writer open, so a build that opened a writer moved
    ``state.db``'s mtime under the stream watchdog (runtime-queue, lane W3-C
    verdict). A read caller that needs "absent" apart from "failed" asks
    :func:`chat_session_store_exists`; the projection accounts a bound session
    in an absent store as :data:`SESSION_DB_ABSENT`.

    WRITE opens a writer, creating the store when it is absent, and runs the
    once-per-process retired-scratch purge.
    """

    resolved = scope or _scope.resolve_process_chat_scope()
    if resolved.refusal is not None:
        # A refused scope (a per-profile home that is gone) opens nothing — a
        # WRITE here would create the store in a directory the record names
        # and nothing else does, a READ would answer from no store.
        return None
    read = SessionDbAccess(access) is SessionDbAccess.READ
    if read and not _store_exists(resolved.db_path):
        return None
    try:
        from hermes_state import SessionDB

        db = SessionDB(db_path=resolved.db_path, read_only=read)
    except Exception:
        return None
    if not read:
        prepare_chat_session_writer(db, resolved)
    return db


@contextmanager
def chat_session_db_read_scope():
    """Attach the process chat ``SessionDB`` read-only for one read and CLOSE it on the way out.

    Every led build used to bind the handle into a local and drop it, so a serve accumulated one
    live SQLite connection per build; SQLite keeps the chat ``-wal`` for as long as a connection is
    open, so that leak decided whether the next boot's core cache could hit. Ownership is a scope.

    ``open_chat_session_db`` answers **None by contract** when the store is unavailable, so the
    release has an explicit ``None`` arm (``contextlib.closing`` over ``None`` would raise at exit),
    and a close that raises is logged at debug, never turned into a failed read.

    Closing cannot poison the key a build is stored under: ``build_snapshot`` stats the input
    fingerprint BEFORE it calls the builder, and the close is key-neutral only because
    ``core_cache._wal_without_frames_is_content_free`` collapses an absent and a frameless WAL.
    The PROCESS head only: the history summary opens each ``per_profile`` head beside it.
    """

    session_db = open_chat_session_db(access=SessionDbAccess.READ)
    try:
        yield session_db
    finally:
        if session_db is not None:
            try:
                session_db.close()
            except Exception:  # a read must not fail on release
                logger.debug("closing the chat SessionDB failed", exc_info=True)


def prepare_chat_session_writer(db: Any, scope: ChatSessionScope) -> None:
    """Apply the existing writer-only preparation to a bare or leased writer."""
    _purge_retired_scratch_once(db, scope.db_path)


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
    try:
        if not Path(db_path).is_file():
            return False
    except (OSError, TypeError, ValueError):
        return False
    return _has_sessions_table(Path(db_path))


def _has_sessions_table(db_path: Path) -> bool:
    """Read-only probe; a probe that cannot answer (busy, unreadable) says yes and the open decides."""
    import sqlite3

    from sqlite_support import read_only_db_uri

    try:
        conn = sqlite3.connect(read_only_db_uri(db_path), uri=True, timeout=1.0)
    except sqlite3.Error:
        return True
    try:
        found = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
        ).fetchone()
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    return found is not None


# db paths whose retired scratch rows this process already purged.
_SCRATCH_PURGED: set[str] = set()


def _purge_retired_scratch_once(db: Any, db_path: Any) -> None:
    """The ONE chokepoint that deletes retired-source scratch sessions.

    Runs once per chat DB per process and REPORTS the count on stderr; a
    purge failure never costs the caller its handle.
    """

    key = str(db_path)
    if key in _SCRATCH_PURGED:
        return
    _SCRATCH_PURGED.add(key)
    try:
        from agent_runtime.chats.sessions.session_extensions import (
            RETIRED_SCRATCH_SOURCE,
            purge_retired_scratch_sessions,
        )

        removed = purge_retired_scratch_sessions(db)
    except Exception as exc:  # reported, never fatal
        logger.warning("retired_scratch_purge_failed db=%s error=%s", key, exc)
        return
    if removed:
        logger.warning(
            "retired_scratch_sessions_purged source=%s count=%d db=%s",
            RETIRED_SCRATCH_SOURCE,
            len(removed),
            key,
        )

