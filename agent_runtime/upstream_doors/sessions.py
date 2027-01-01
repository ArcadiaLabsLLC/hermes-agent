"""The session store: its storage handle and holder, and the SQL pieces of upstream's conversation store the fork's own reads and writes reuse (``persistence``, ``persistence_assembly``).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-SESSION-STORE-PUBLISHES-THE-READS-AND-WRITES-THE-FORK-USES``
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

__layer__ = "models"
__all__ = [
    "agent_session_store",
    "session_last_message_sql",
    "session_record_row",
    "transcript_rows",
    "conversation_messages",
    "is_session_store",
    "read_through",
    "session_active_transcript_counts",
    "session_chain_search_where",
    "session_check_transcript_write_guards",
    "session_clone_message_rows",
    "session_db_execute_write",
    "session_db_read_all",
    "session_db_resume_lineage_ids",
    "session_dedupe_display_generations",
    "session_store",
    "session_store_holder",
    "session_store_path",
    "session_store_replaced",
]


def session_store(store: object):
    """Return the upstream handle or bound store. Reject foreign objects without probing private fields."""
    if not is_session_store(store):
        raise RuntimeError("this needs a session store handle")
    return store


def session_record_row(store, session_id: str) -> dict | None:
    """Project a stored session for chat ownership, history and wire consumers."""
    record = store.sessions.get(session_id)
    return None if record is None else record.as_session_row()


def session_last_message_sql(session_id: str) -> str:
    """The SQL of when *session_id* (an SQL expression) was last talked in: its newest message, a time no clock can have
    been at left out as upstream's lists do (``rules.EPOCH_MIN``); NULL when it has none."""
    from persistence.sqlite.conversation._store.rules import EPOCH_MAX, EPOCH_MIN

    return ("(SELECT MAX(said.timestamp) FROM messages said INDEXED BY idx_messages_session "
            f"WHERE said.session_id={session_id} AND said.timestamp BETWEEN {EPOCH_MIN!r} AND {EPOCH_MAX!r})")


def transcript_rows(store, session_id: str, request=None) -> list[dict]:
    """Display rows retain stored bodies and metadata, including tool calls."""
    from persistence.conversation.messages import TranscriptRead

    return [row.as_wire_row() for row in store.messages.read_transcript(session_id, request or TranscriptRead())]


def conversation_messages(store, session_id: str, request) -> list[dict]:
    """Project the model's replay, with the caller's lineage and repair policy."""
    return [row.as_openai_message() for row in store.messages.read_conversation(session_id, request)]


def agent_session_store(agent: object):
    """An agent's explicit persistence handle or a native handle lent as its session database."""
    for candidate in (getattr(agent, "persistence", None), getattr(agent, "_session_db", None)):
        if is_session_store(candidate):
            return session_store(candidate)
    return None


def session_store_path(store: object) -> Path | None:
    """The file holding the store behind *store* (``persistence_assembly.store_location`` of its
    scope), the ``db_path`` the old ``SessionDB`` carried; ``None`` when no store handle is behind it
    (a fake, ``None``) or the provider keeps no file."""
    try:
        handle = session_store(store)
    except RuntimeError:
        return None
    from persistence_assembly import store_location

    return store_location(handle.scope)


def session_store_holder(store: object):
    """``persistence.sqlite._backend.SQLiteStore.holder`` — the SQLite holder behind a store handle
    (:func:`session_store`), for the fork reads and writes upstream's storage interface has no verb
    for. Read by ``history_controls.py`` and the session doors below."""
    from persistence_assembly import Persistence

    store = session_store(store)
    if isinstance(store, Persistence):
        store = store._bound_store()
    return store.holder()


def session_store_replaced(store: object) -> bool:
    """``StoreHolder._db_file_was_replaced``: another file, or none, is where the one this handle has open was."""
    return session_store_holder(store)._db_file_was_replaced()


@contextmanager
def read_through(store: object) -> Iterator[object | None]:
    """A reader over one of the read connections *store* holds open, lent until the block ends. None where none is free
    (``StoreHolder._read_ctx(pooled_only=True)``, which never waits), the store is closed or its file was replaced."""
    from agent_runtime.upstream_doors.plain_reader import LentConnection
    from persistence.sqlite._backend import SQLiteBackend

    try:
        holder = None if session_store_replaced(store) else session_store_holder(store)
    except RuntimeError:
        holder = None
    if holder is None:
        yield None
        return
    with holder._read_ctx(pooled_only=True) as conn:
        yield None if conn is None else SQLiteBackend.lending(
            store.scope.hermes_home_key, LentConnection(holder, conn)).open(store.scope)


def is_session_store(store: object) -> bool:
    """Recognize upstream handles and bound stores, independently of chat ownership."""
    from persistence.sqlite._backend import SQLiteStore
    from persistence_assembly import Persistence

    return isinstance(store, (SQLiteStore, Persistence))


def session_db_read_all(session_db: object, sql: str, params: object = ()) -> list:
    """``StoreHolder._read_all`` — upstream's pooled read connection, for a fork read
    upstream has no public door for. Read by
    ``chat_history/history_rows.py::_session_rows_by_id``."""
    return session_store_holder(session_db)._read_all(sql, params)


def session_db_execute_write(session_db: object, fn, **kwargs: object):
    """``StoreHolder._execute_write`` — upstream's one writer transaction (``BEGIN IMMEDIATE``, its
    retry and commit), for a fork write upstream's storage interface has no verb for; *fn* gets the
    connection and its return value is returned."""
    return session_store_holder(session_db)._execute_write(fn, **kwargs)


def session_dedupe_display_generations(holder: object, rows: list, **kwargs: object) -> list:
    """``persistence.sqlite.conversation._store.messages._dedupe_display_generations`` — the display
    dedupe every display projection applies; read by ``history_controls.py`` (branch prefix)."""
    from persistence.sqlite.conversation._store.messages import _dedupe_display_generations

    return _dedupe_display_generations(holder, rows, **kwargs)


def session_check_transcript_write_guards(holder: object, conn: object, session_id: str,
                                          compression_lock_holder: str | None, **kwargs: object) -> None:
    """``persistence.sqlite.conversation._store.messages._check_transcript_write_guards`` — upstream's
    turn-lease and compression-lock refusals, inside the caller's write transaction; read by
    ``history_controls.py`` (rewind redo, branch)."""
    from persistence.sqlite.conversation._store.messages import _check_transcript_write_guards

    _check_transcript_write_guards(holder, conn, session_id, compression_lock_holder, **kwargs)


def session_clone_message_rows(holder: object, conn: object, tail_ids: list[int], **kwargs: object) -> None:
    """``persistence.sqlite.conversation._store.messages._clone_message_rows`` — clone message rows
    inside the caller's write transaction; read by ``history_controls.py::branch_before_message``."""
    from persistence.sqlite.conversation._store.messages import _clone_message_rows

    _clone_message_rows(holder, conn, tail_ids, **kwargs)


def session_active_transcript_counts(conn: object, session_id: str) -> tuple[int, int]:
    """``persistence.sqlite.conversation._store.messages._active_transcript_counts`` — active message
    and tool-call counts on the caller's connection; read by ``history_controls.py`` (redo, branch)."""
    from persistence.sqlite.conversation._store.messages import _active_transcript_counts

    return _active_transcript_counts(conn, session_id)


def session_db_resume_lineage_ids(session_db: object, session_id: str) -> list[str]:
    """The verified compression lineage a display resume loads, through upstream's public lineage
    verb (``SQLiteLineageRepository.resume_lineage_ids``); read by
    ``history_controls.py``."""
    return list(session_store(session_db).lineage.resume_lineage_ids(session_id))


def session_chain_search_where(where_sql: str, id_needle: str, search_needle: str) -> tuple[str, list]:
    """``persistence.sqlite.conversation._store.sessions._chain_search_where`` — upstream's stored session.list
    search rule (own id, forward compression chain, titles, punctuation-stripped), so the persona chat list
    (``agent_runtime/chats/sessions/instance_history.py``) finds a chat exactly as upstream's list does."""

    from persistence.sqlite.conversation._store.sessions import _chain_search_where

    return _chain_search_where(where_sql, id_needle, search_needle)
