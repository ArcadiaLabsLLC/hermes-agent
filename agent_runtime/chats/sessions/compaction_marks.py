"""After a compression, what each rewritten row shows a person.

Upstream's compressor writes for the model: a summary as a row of its own, a summary around a real reply, a running
request repeated in a frame. Its own screens take that text off as they draw; whoever reads the rows themselves
(``session.resume``'s ``messages``) needs it said in ``display_metadata``: ``model_only`` for a row with nothing of the
person's or the agent's in it (a tool result cut short and replies joined into one too: the whole ones are shown),
``display_text`` for the real words of one that has some, and ``first_at``, when they were first said (such a row has
the compression's own time; a plain copy keeps its first one, so a compressed chat reads in order by time). What a
row's earlier copy recorded and the rewrite dropped (``submission_id``, which joins a turn to its facts) comes back
with it.
"""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all

__layer__ = "stores"
__all__ = ["mark_compacted_rows"]


def mark_compacted_rows(db: Any, session_id: str) -> None:
    """Mark *session_id*'s rows, the part of a chat a compression has just written or an old chat's; again changes nothing."""

    from persistence.conversation.messages import RowVisibility, TranscriptRead, TranscriptView
    from session_rules.turns import MODEL_ONLY_DISPLAY_METADATA_KEY, flatten_message_text, project_compaction_message_for_display

    chat = [*db.lineage.lineage(session_id)] or [session_id]
    parts = ",".join("?" * len(chat))
    recorded: dict[str, tuple[int, dict[str, Any]]] = {}  # message uid -> its first copy that records anything
    for row_id, uid, metadata in session_db_read_all(
            db, f"SELECT id, message_uid, display_metadata FROM messages WHERE session_id IN ({parts}) "
                "AND message_uid IS NOT NULL AND _compressed_summary=0 AND json_valid(display_metadata) ORDER BY id", chat):
        recorded.setdefault(uid, (row_id, json.loads(metadata)))
    # A tool result cut short for the model, whose whole one stands earlier in the chat.
    cut = {row_id for (row_id,) in session_db_read_all(
        db, f"WITH whole AS MATERIALIZED (SELECT message_uid, id, content FROM messages WHERE session_id IN ({parts}) "
            "AND role='tool' AND message_uid IS NOT NULL AND (active=1 OR compacted=1)) "
            "SELECT m.id FROM messages m JOIN whole w ON w.message_uid=m.message_uid AND w.id<m.id "
            "WHERE m.session_id=? AND m.role='tool' AND w.content<>m.content", [*chat, session_id])}
    before = chat[:chat.index(session_id)] if session_id in chat else []
    stands = {uid for (uid,) in session_db_read_all(
        db, f"SELECT DISTINCT message_uid FROM messages WHERE session_id IN ({','.join('?' * len(before))}) "
            "AND _compressed_summary=0 AND (active=1 OR compacted=1)", before)} if before else set()
    marks, rows = [], list(db.messages.read_transcript(session_id, TranscriptRead(view=TranscriptView.ALL)))
    said_again = {row.message_uid for row in rows if row.visibility is RowVisibility.ACTIVE and not row.compressed_summary}
    for row in rows:
        if row.role not in ("user", "assistant", "tool") or row.visibility is RowVisibility.REWOUND:
            continue
        held, mark = row.display_metadata or {}, {}
        absorbed = json.loads(row.absorbed_message_uids or "[]")
        for uid in (row.message_uid, *absorbed):  # a summary took the request in
            first_id, said = recorded.get(uid, (row.id, {}))
            # MUTATION: take a later copy's too and test_old_chat_parts's first reply is hidden with the joined one.
            mark = mark or {key: value for key, value in said.items() if key not in held and first_id < row.id}
        # A summary around the running request, which stands again after it.
        # MUTATION: leave that out and test_a_message_the_summary_took_in finds it twice.
        twice = row.compressed_summary and row.message_uid in said_again
        # Replies joined for the model once the summary took what stood between them; each stands in an earlier part.
        # MUTATION: leave that out and test_old_chat_parts reads the first two replies again as one.
        joined = absorbed and not row.compressed_summary and stands.issuperset((row.message_uid, *absorbed))
        shown = None if row.id in cut or twice or joined else project_compaction_message_for_display(row.as_wire_row())
        # MUTATION: mark neither and test_authority_compressed_chat reads the summary in the chat.
        if shown is None:
            mark[MODEL_ONLY_DISPLAY_METADATA_KEY] = True
        elif shown.get("content") != row.content and not row.display_kind:  # a report row's display_text is its own line
            mark["display_text"] = words = flatten_message_text(shown.get("content"))
            ((first,),) = session_db_read_all(  # the latest before: the same words may have been said long ago too
                db, f"SELECT MAX(timestamp) FROM messages WHERE session_id IN ({parts}) AND role=? AND content=? "
                    "AND timestamp<?", [*chat, row.role, words, row.timestamp])
            if first is not None:
                mark["first_at"] = first
        if any(held.get(key) != value for key, value in mark.items()):
            marks.append((json.dumps(mark), row.id))
    if marks:
        session_db_execute_write(db, lambda conn: conn.executemany(
            "UPDATE messages SET display_metadata=json_patch(COALESCE(display_metadata,'{}'),?) WHERE id=?", marks))
