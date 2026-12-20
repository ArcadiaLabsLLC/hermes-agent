"""Retain journal evidence while projecting only a chat's native membership."""
from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import json

from agent_runtime.chats.sessions import session_store_reads
from agent_runtime.chat_turn import mission_chat_turn_records
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import logical_persona_chat_client_message_id

__layer__ = "stores"


def history_turn_records(db, session_id, raw_messages, *, origin_for=None):
    visible = {_logical(row) for row in raw_messages if isinstance(row, dict)} - {None}
    records = mission_chat_turn_records(session_id=session_id, **({"origin_for": origin_for} if origin_for else {}))
    if not session_store_reads.is_store(db):
        return records
    tip = session_store_reads.resume_tip(db, session_id)
    archived = {logical_persona_chat_client_message_id(value)
                for value in session_store_reads.archived_history_message_ids(db, tip)} - visible - {None}
    own = [row for row in records if row.get("client_message_id") not in archived]
    inherited = []
    for source in history_source_sessions(db, session_id):
        inherited.extend({**record, "_history_source_session": source}
                         for record in mission_chat_turn_records(session_id=source)
                         if record.get("client_message_id") in visible)
    by_id = {record["client_message_id"]: record for record in reversed(inherited)}
    by_id.update({record["client_message_id"]: record for record in own})
    return list(by_id.values())


def history_source_sessions(db, session_id):
    """Native prefix-branch provenance shared by activity and file attribution."""
    seen, sources = {session_id}, []
    current = session_id
    # Follow explicit branch provenance, never compression ancestry or an
    # ambient default chat. Read retained source journals even if the source
    # was subsequently rewound; the copied native prefix is the membership pin.
    while True:
        row = session_record_row(db, current) or {}
        config = row.get("model_config") or {}
        config = json.loads(config) if isinstance(config, str) else config
        source = config.get("history_source_session")
        if not source or source in seen or len(seen) > 100:
            break
        seen.add(source)
        sources.append(source)
        current = source
    return sources


def _logical(row):
    return logical_persona_chat_client_message_id(
        row.get("platform_message_id") or row.get("message_id") or row.get("client_message_id"))
