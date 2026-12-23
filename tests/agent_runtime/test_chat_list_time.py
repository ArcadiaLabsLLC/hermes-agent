"""A chat stands in the list by when it was last talked in, not by when it was closed."""

import time

from agent_runtime.chat_history import chat_history_row
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.vocabulary import iso_timestamp
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store


def test_leaving_a_chat_does_not_move_it_in_the_list(tmp_path):
    db = open_test_store(db_path=tmp_path / "state.db")
    try:
        talked = time.time() - 1260
        db.sessions.create(NewSession(session_id="chat", source="persona_chat"))
        db.messages.append("chat", NewMessage(role="user", content="hello", timestamp=talked))
        db.sessions.end("chat", "viewer_left")
        raw = session_record_row(db, "chat")
        assert raw["ended_at"] > talked + 1000

        row = chat_history_row(raw, persona_id="neko", instance_id="", session_id="chat", session_db=db)

        assert row["updated_at"] == iso_timestamp(talked)
    finally:
        db.close()
