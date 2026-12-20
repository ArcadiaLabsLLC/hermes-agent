"""Reads on a chat's native session store: its SQLite holder, the compression tip a resume lands on and the
message ids a rewind archived.

Fork-owned, over upstream's storage door; every read takes the store handle
``persistence_assembly.open_persistence(profile_scope())`` returns or its bound store. Sessions, the curation
memo and history's undo, redo and branch verbs read the same answers.
"""
from __future__ import annotations

from agent_runtime.upstream_doors import is_session_store, session_db_resume_lineage_ids, session_store_holder

__layer__ = "stores"


def store_holder(store):
    """The SQLite holder behind ``store`` (``upstream_doors.session_store_holder``)."""
    return session_store_holder(store)


def is_store(store) -> bool:
    """Whether a holder is reachable behind ``store`` (a fake or absent store is not)."""
    return is_session_store(store)


def resume_tip(store, session_id: str) -> str:
    """The compression tip a resume of ``session_id`` lands on."""
    from persistence.sqlite.conversation._store.messages import resolve_resume_session_id

    return resolve_resume_session_id(store_holder(store), session_id)


def persona_chat_native_tip(session_db, root_session_id: str) -> str:
    """The session a persona chat's next turn lands on: the root's resume target through its lineage
    (the root itself on a fake or absent store)."""
    from agent_runtime.upstream_doors import session_store

    if not is_session_store(session_db):
        return root_session_id
    return session_store(session_db).lineage.resolve_resume_target(root_session_id)


def archived_history_message_ids(store, session_id: str) -> list[str]:
    """Only identity columns for rewind archives; never reload message bodies."""
    holder = store_holder(store)
    lineage = session_db_resume_lineage_ids(store, session_id)
    with holder._read_ctx() as conn:
        return [row[0] for row in conn.execute(
            "SELECT platform_message_id FROM messages WHERE session_id IN ("
            + ", ".join("?" for _ in lineage)
            + ") AND active = 0 AND COALESCE(compacted, 0) = 0 AND platform_message_id IS NOT NULL",
            tuple(lineage))]
