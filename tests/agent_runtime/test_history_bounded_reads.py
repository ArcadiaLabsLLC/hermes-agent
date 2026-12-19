"""The turn-id matcher the context filter uses, and the public latest-eight read."""

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage
from agent_runtime.chat_turn import reads
from agent_runtime.prompt_observability.safe_views import _chat_history_context
from tests._downstream.state_db_scope import open_test_store


def test_a_turn_message_matches_its_exact_id_and_every_colon_suffix():
    ids = frozenset({"a", "a:b", ":", "---"})
    for message_id in ("a", "a:b", "a:b:c", "ab", "---:suffix", "", "other", ":x"):
        assert reads.is_turn_message(message_id, ids) == any(
            message_id == key or message_id.startswith(key + ":") for key in ids), message_id


def test_prompt_history_limits_materialization_before_empty_filter(tmp_path, monkeypatch):
    db = open_test_store(db_path=tmp_path / "state.db")
    try:
        db.sessions.create(NewSession(session_id="chat", source="test"))
        for index in range(24):
            db.messages.append("chat", NewMessage(role="user", content="" if index == 22 else f"row-{index}"))
        from persistence.conversation.messages import TranscriptRead
        original = db.messages.read_transcript
        expected = [row.as_wire_row() for row in original("chat")[-8:]]
        seen = []
        def limited(session_id, request):
            assert request == TranscriptRead(limit=8, latest=True)
            result = original(session_id, request)
            seen.extend(result)
            return result
        monkeypatch.setattr(db.messages, "read_transcript", limited)
        rows = _chat_history_context(session_db=db, session_id="chat")
        assert len(seen) == 8
        assert [row["text"] for row in rows] == [row["content"] for row in expected if row["content"]]
        assert [row["timestamp"] for row in rows] == [str(row.get("created_at") or row.get("timestamp") or "") for row in expected if row["content"]]
    finally:
        db.close()
