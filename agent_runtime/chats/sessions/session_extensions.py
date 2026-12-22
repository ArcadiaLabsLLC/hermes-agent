"""Purges the retired scratch sessions of a SessionDB.

One writer transaction through the store holder (``upstream_doors.session_db_execute_write``), then upstream's
``session_retention.remove_session_files``.
"""
from pathlib import Path
from typing import Any, Optional

__layer__ = "policy"


# The source persona scratch turns carried before they adopted upstream's hidden
# ``"tool"`` source (``agent_runtime.vocabulary.turn_binding.PERSONA_CHAT_SCRATCH_SOURCE``).
# It left upstream's hidden list with that move, so a row still carrying it is
# recall-reachable raw scratch. Retired rows are DELETED, never re-labelled.
RETIRED_SCRATCH_SOURCE = "agent_runtime_persona_chat_scratch"


def purge_retired_scratch_sessions(db: Any, sessions_dir: Optional[Path] = None) -> list[str]:
    """Delete every session still carrying :data:`RETIRED_SCRATCH_SOURCE`.

    Children of a purged row are detached, not deleted (``delete_session``'s
    child semantics). Returns the purged ids so the caller reports the count.
    A store with no such row is answered by one indexed read, without a writer
    transaction, so the purge is cheap enough to run at every writer open.
    """

    from agent_runtime.upstream_doors import session_db_read_all

    if not session_db_read_all(db, "SELECT 1 FROM sessions WHERE source = ? LIMIT 1", (RETIRED_SCRATCH_SOURCE,)):
        return []
    removed: list[str] = []

    def _do(conn):
        ids = [
            row[0]
            for row in conn.execute(
                "SELECT id FROM sessions WHERE source = ?", (RETIRED_SCRATCH_SOURCE,)
            ).fetchall()
        ]
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE sessions SET parent_session_id = NULL "
            f"WHERE parent_session_id IN ({placeholders}) AND id NOT IN ({placeholders})",
            tuple(ids + ids),
        )
        conn.execute(f"DELETE FROM messages WHERE session_id IN ({placeholders})", tuple(ids))
        conn.execute(f"DELETE FROM sessions WHERE id IN ({placeholders})", tuple(ids))
        removed.extend(ids)
        return ids

    _write_and_remove_files(db, _do, removed, sessions_dir)
    return removed


def _write_and_remove_files(db: Any, write, removed: list[str], sessions_dir: Optional[Path]) -> None:
    from session_retention import remove_session_files

    from agent_runtime.upstream_doors import session_db_execute_write

    session_db_execute_write(db, write)
    if removed:
        remove_session_files(sessions_dir, removed)
