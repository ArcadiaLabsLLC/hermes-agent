"""The session store: its storage handle and holder, and the SQL pieces of upstream's conversation store the fork's own reads and writes reuse (``persistence``, ``persistence_assembly``).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-SESSION-STORE-PUBLISHES-THE-READS-AND-WRITES-THE-FORK-USES``
"""

from __future__ import annotations

from pathlib import Path

__layer__ = "models"
__all__ = [
    "agent_session_store",
    "session_record_row",
    "transcript_rows",
    "conversation_messages",
    "is_session_store",
    "non_continuation_child_filter",
    "session_active_transcript_counts",
    "session_chain_search_where",
    "session_check_transcript_write_guards",
    "session_clone_message_rows",
    "session_db_active_clause",
    "session_db_display_messages",
    "session_db_execute_write",
    "session_db_list_row",
    "session_db_read_all",
    "session_db_resume_lineage_ids",
    "session_dedupe_display_generations",
    "session_fetch_conversation_rows",
    "session_list_columns_sql",
    "session_rows_to_conversation",
    "session_store",
    "session_store_holder",
    "session_store_path",
    "session_turn_lease_key",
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


def is_session_store(store: object) -> bool:
    """Recognize upstream handles and bound stores, independently of chat ownership."""
    from persistence.sqlite._backend import SQLiteStore
    from persistence_assembly import Persistence

    return isinstance(store, (SQLiteStore, Persistence))


def session_db_read_all(session_db: object, sql: str, params: object = ()) -> list:
    """``StoreHolder._read_all`` — upstream's pooled read connection, for a fork read
    upstream has no public door for. Read by
    ``persona_chat_history/history_rows.py::_session_rows_by_id`` and
    ``persona_chat_history/deliveries.py::chat_dispatch_deliveries``."""
    return session_store_holder(session_db)._read_all(sql, params)


def session_db_execute_write(session_db: object, fn, **kwargs: object):
    """``StoreHolder._execute_write`` — upstream's one writer transaction (``BEGIN IMMEDIATE``, its
    retry and commit), for a fork write upstream's storage interface has no verb for; *fn* gets the
    connection and its return value is returned."""
    return session_store_holder(session_db)._execute_write(fn, **kwargs)


def session_db_active_clause(include_inactive: bool, include_compacted: bool) -> str:
    """``persistence.sqlite.conversation._store.messages._active_clause`` — the ``AND active ...``
    predicate the store's transcript reads use for a view; read by ``session_lineage_stamp``."""
    from persistence.sqlite.conversation._store.messages import _active_clause

    return _active_clause(include_inactive, include_compacted)


def session_db_display_messages(session_db: object, rows: list, *, warn_context: str) -> list[dict]:
    """``_store.messages._dedupe_display_generations`` then ``_row_to_message_dict`` (summary flag
    on) — the display read's dedupe and decode of raw ``messages`` rows; read by
    ``session_lineage_stamp.lineage_tool_rows``."""
    from persistence.sqlite.conversation._store.messages import _row_to_message_dict

    holder = session_store_holder(session_db)
    return [_row_to_message_dict(holder, row, warn_context=warn_context, summary_flag=True)
            for row in session_dedupe_display_generations(holder, rows)]


def session_dedupe_display_generations(holder: object, rows: list, **kwargs: object) -> list:
    """``persistence.sqlite.conversation._store.messages._dedupe_display_generations`` — the display
    dedupe every display projection applies; read by :func:`session_db_display_messages` and
    ``history_controls.py`` (bounded display history, branch prefix)."""
    from persistence.sqlite.conversation._store.messages import _dedupe_display_generations

    return _dedupe_display_generations(holder, rows, **kwargs)


def session_fetch_conversation_rows(holder: object, session_ids: list, active_clause: str, **kwargs: object) -> list:
    """``persistence.sqlite.conversation._store.messages._fetch_conversation_rows`` — the raw rows of a
    lineage's sessions; read by ``history_controls.py::display_history_through`` (its row bound must
    apply before the dedupe, which upstream's ``display_generations`` verb cannot take)."""
    from persistence.sqlite.conversation._store.messages import _fetch_conversation_rows

    return _fetch_conversation_rows(holder, session_ids, active_clause, **kwargs)


def session_rows_to_conversation(holder: object, rows: list, **kwargs: object) -> list[dict]:
    """``persistence.sqlite.conversation._store.messages._rows_to_conversation`` — decode deduped rows
    into replay messages; read by ``history_controls.py::display_history_through``."""
    from persistence.sqlite.conversation._store.messages import _rows_to_conversation

    return _rows_to_conversation(holder, rows, **kwargs)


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


def session_turn_lease_key(session_db: object, conn: object, session_id: str) -> str:
    """``persistence.sqlite.conversation._store.compression._session_turn_lease_key_on_conn`` — the
    ``session_turn_leases`` key of a session's conversation, read on *conn*; read by
    ``persona_chat_history/suggestion_context.py`` (the coordination repository reads one named
    holder's lease only)."""
    from persistence.sqlite.conversation._store.compression import _session_turn_lease_key_on_conn

    return _session_turn_lease_key_on_conn(session_store_holder(session_db), conn, session_id)


def session_db_list_row(row: object) -> dict:
    """Apply the SQLite list projection to a row selected by the history query.

    Kept, with :func:`session_list_columns_sql`, over the public ``SQLiteSessionRepository.list_row`` /
    ``last_active``: those read one session each and ``list_row`` answers the picker columns only, while
    ``history_rows._session_rows_by_id`` reads every wanted row with the list's full projection in one query."""
    from persistence.sqlite.conversation._store.sessions import _list_row

    return _list_row(row)


def session_db_resume_lineage_ids(session_db: object, session_id: str) -> list[str]:
    """The verified compression lineage a display resume loads, through upstream's public lineage
    verb (``SQLiteLineageRepository.resume_lineage_ids``); read by
    ``deliveries.py::chat_dispatch_deliveries`` and ``history_controls.py``."""
    return list(session_store(session_db).lineage.resume_lineage_ids(session_id))


def session_list_columns_sql(alias: str = "s") -> str:
    """``list_sessions_rich``'s preview and ``last_active`` columns for a
    ``sessions {alias}`` row (``persistence.sqlite.conversation._store.sql_common._sql_preview_raw`` /
    ``_sql_session_last_active``); read by ``history_rows.py::_session_rows_by_id``."""
    from persistence.sqlite.conversation._store.sql_common import _sql_preview_raw, _sql_session_last_active

    return f"{_sql_preview_raw(f'{alias}.id')}, {_sql_session_last_active(alias)} AS last_active"


def non_continuation_child_filter(alias: str = "") -> str:
    """``persistence.sqlite.conversation._store.sessions._NON_CONTINUATION_CHILD_FILTER_SQL``
    for column prefix *alias* (``""``, ``"c."``) — upstream's one owner of "this
    child is NOT a compression continuation" (branch / delegate / reset forks,
    tool sessions; markers bound to the parent id). Every ``?`` in the clause
    binds the parent id. Read by
    ``agent_runtime/chats/sessions/session_extensions.py::delete_compression_lineage``; upstream
    2759f0fe97 keeps the constant, built by ``_non_continuation_child_sql``."""
    from persistence.sqlite.conversation._store.sessions import _NON_CONTINUATION_CHILD_FILTER_SQL

    return _NON_CONTINUATION_CHILD_FILTER_SQL.format(alias=alias)


def session_chain_search_where(where_sql: str, id_needle: str, search_needle: str) -> tuple[str, list]:
    """``persistence.sqlite.conversation._store.sessions._chain_search_where`` — upstream's stored session.list
    search rule (own id, forward compression chain, titles, punctuation-stripped), so the persona chat list
    (``agent_runtime/chats/sessions/instance_history.py``) finds a chat exactly as upstream's list does."""

    from persistence.sqlite.conversation._store.sessions import _chain_search_where

    return _chain_search_where(where_sql, id_needle, search_needle)
