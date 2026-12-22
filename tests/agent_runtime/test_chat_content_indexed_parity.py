"""The indexed tool-content read answers exactly what the full display read answers (lineage-stamp plan S2)."""
from __future__ import annotations

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json

import pytest

from agent_runtime.upstream_doors import session_db_execute_write, session_store_holder
from agent_runtime.chats.sessions.persona_chat_history import content
from tests._downstream.state_db_scope import open_test_store
from persistence.sqlite.conversation._store.messages import _clone_message_rows

IDS = ("call-a", "call-h", "call-b", "call-dup", "call-r", "missing", "call with space")


def _calls(call_id, secret="fixture-private"):
    return [{"id": call_id, "type": "function", "function": {
        "name": "inspect", "arguments": json.dumps({"api_key": secret, "path": call_id})}}]


def _lineage(db):
    """root (compaction-archived generation + hidden + rewound rows) --compression--> tip."""
    db.sessions.create(NewSession(session_id="root", source="tui"))
    db.messages.append("root", NewMessage(role="user", content="q1"))
    first = db.messages.append('root', NewMessage.from_live(dict(tool_calls=_calls('call-a'), role='assistant', content=None)))
    second = db.messages.append(
        "root", NewMessage(tool_call_id="call-a", tool_name="inspect", role="tool", content="result a " * 50)
    )
    db.messages.append('root', NewMessage.from_live(dict(tool_calls=_calls('call-h'), display_kind='hidden', role='assistant', content=None)))
    db.messages.append(
        "root",
        NewMessage(
            tool_call_id="call-h", tool_name="inspect", display_kind="hidden", role="tool", content="hidden result"
        ),
    )
    db.messages.append('root', NewMessage.from_live(dict(tool_calls=_calls('call-r'), role='assistant', content=None)))
    rewound = db.messages.append(
        "root", NewMessage(tool_call_id="call-r", tool_name="inspect", role="tool", content="rewound result")
    )

    holder = session_store_holder(db)

    def archive(conn):
        # A compaction generation: the protected tail is cloned live, the originals archived.
        _clone_message_rows(holder, conn, [first, second])
        conn.execute("UPDATE messages SET active = 0, compacted = 1 WHERE id IN (?, ?)", (first, second))
        conn.execute("UPDATE messages SET active = 0, compacted = 0 WHERE id = ?", (rewound,))

    session_db_execute_write(db, archive)
    db.sessions.end("root", "compression")
    db.sessions.create(NewSession(session_id="tip", source="tui", parent_session_id="root"))
    db.messages.append('tip', NewMessage.from_live(dict(tool_calls=_calls('call-b') + _calls('call-dup'), role='assistant', content=None)))
    db.messages.append(
        "tip", NewMessage(tool_call_id="call-b", tool_name="inspect", role="tool", content="result b")
    )
    db.messages.append(
        "tip", NewMessage(tool_call_id="call-dup", tool_name="inspect", role="tool", content="dup one")
    )
    db.messages.append(
        "tip", NewMessage(tool_call_id="call-dup", tool_name="inspect", role="tool", content="dup two")
    )


def _outcome(db, session_id, content_id, field):
    try:
        return "text", content._tool_text(db, session_id, content_id, field=field)
    except content.ContentReadRefused as refused:
        return "refused", str(refused)


@pytest.mark.parametrize("field", ["tool_input", "tool_result"])
def test_indexed_and_full_reads_agree_for_every_tool_id(tmp_path, monkeypatch, field):
    db = open_test_store(tmp_path / "state.db")
    _lineage(db)
    indexed = {(sid, cid): _outcome(db, sid, cid, field) for sid in ("root", "tip") for cid in IDS}
    monkeypatch.setattr("agent_runtime.chats.sessions.session_lineage_stamp.lineage_tool_rows", lambda *a, **k: None)
    full = {(sid, cid): _outcome(db, sid, cid, field) for sid in ("root", "tip") for cid in IDS}
    db.close()
    assert indexed == full
    # Positive controls: the fixture really exercises a found row, a lineage ancestor and redaction.
    assert full[("tip", "call-a")][0] == "text" and full[("tip", "call-b")][0] == "text"
    assert all(full[("tip", cid)][0] == "refused" for cid in ("call-h", "missing"))
    # Only the tool RESULT of call-r was rewound; its call stays displayed.
    assert full[("tip", "call-r")][0] == ("refused" if field == "tool_result" else "text")
    assert "fixture-private" not in full[("tip", "call-a")][1]


def test_the_indexed_read_is_actually_taken(tmp_path, monkeypatch):
    """Without this, parity could hold because both sides took the full read."""
    db = open_test_store(tmp_path / "state.db")
    _lineage(db)
    monkeypatch.setattr("agent_runtime.chats.sessions.persona_chat_history.thread_reader.stored_messages",
                        lambda *a, **k: pytest.fail("full read taken for a plain tool id"))
    assert _outcome(db, "tip", "call-a", "tool_result")[0] == "text"
    assert _outcome(db, "tip", "call-a", "tool_input")[0] == "text"
    db.close()
