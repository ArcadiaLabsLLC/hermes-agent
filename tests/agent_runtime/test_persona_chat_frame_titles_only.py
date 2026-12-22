"""The agent-list frame's chats carry titles only (owner ruling 2026-11-23, "Yes, titles only").

RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT: every reply's
``persona_chat_turn`` overlay curated every stored row of the live chat (3.6–5.2 s on the
owner's Neko chat) to fill a 40-row tail the frame then threw away for its history rows and
kept only for the channel's ``conversation.messages``. The frame's chat rows are now the
session row; a chat's transcript is its own read when it is opened; the banners read the
chat's dispatch deliveries off their stored markers.
"""

from __future__ import annotations


import json

from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.chats import persona_chat_frame_history
from agent_runtime.chats.sessions.persona_chat_history import thread_reader
from agent_runtime.chat_views import operator_channel_rows
from tests.agent_runtime.chat_history_fakes import FakeHistorySessionDB

INSTANCE = "personainst_dev_agent_1"


def _instance(session_id: str) -> PersonaInstance:
    return PersonaInstance(
        id=INSTANCE, persona_id="dev", role="dev", display_name=INSTANCE,
        runtime_root="test-runtime", mode="chat",
        default_chat_session_id=session_id,
    )


def test_a_frame_chat_row_reads_no_transcript(isolate_agent_runtime_root, monkeypatch):
    """MUTATION (red recorded 2026-11-23): read the transcript whatever ``transcript`` says in
    ``history_rows.chat_history_row`` -> the transcript is read and the row carries messages."""

    sessions = [{
        "id": "chat_1", "source": "agent_runtime_persona_chat", "title": "Plan the release",
        "preview": "Ready when you are.", "message_count": 2,
        "started_at": "2026-11-23T10:00:00Z", "last_active": "2026-11-23T10:05:00Z",
        "model_config": json.dumps({"persona_instance_id": INSTANCE}),
    }]
    db = FakeHistorySessionDB(sessions, messages=[
        {"id": "m1", "session_id": "chat_1", "role": "user", "content": "Go"},
        {"id": "m2", "session_id": "chat_1", "role": "assistant", "content": "Done."},
    ])
    curated: list[str] = []
    real = thread_reader.chat_lines

    def counting(session_db, session_id):
        curated.append(session_id)
        return real(session_db, session_id)

    monkeypatch.setattr("agent_runtime.chats.sessions.persona_chat_history.history_rows.chat_lines", counting)

    row = persona_chat_frame_history(persona_instances=[_instance("chat_1")], session_db=db)[0]

    assert curated == []
    assert row["messages"] == []
    assert "visible_message_count" not in row
    assert row["title"] == "Plan the release"
    assert row["last_message_preview"] == "Ready when you are."
    assert row["redaction_status"] == "safe"
    # Positive control: the on-demand summary still reads the transcript.
    from agent_runtime.chats import persona_chat_history_summary

    full = persona_chat_history_summary(persona_instances=[_instance("chat_1")], session_db=db)[0]
    assert curated == ["chat_1"]
    assert [message["text"] for message in full["messages"]] == ["Go", "Done."]


def test_a_frame_channel_carries_no_transcript():
    """MUTATION (red recorded 2026-11-23): keep the conversation's messages in
    ``operator_channels.listing.operator_channel_rows`` -> the channel still carries the transcript."""

    deliveries = [{"dispatch_id": "dispatch_1", "notify_operator": True, "state": "completed",
                   "target_session_id": "", "target_name": ""}]
    channel = {
        "channel_id": "chan_1", "message_count": 7,
        "history": {"session_id": "chat_1", "messages": [], "dispatch_deliveries": deliveries},
        "conversation": {"title": "Plan the release", "state": "open", "messages": [{"id": "m1"}]},
    }

    framed = operator_channel_rows([channel])[0]

    assert framed["conversation"] == {
        "title": "Plan the release", "state": "open", "messages": [], "messages_evicted": True}
    assert framed["dispatch_deliveries"] == deliveries
    assert framed["message_count"] == 7
    # The channel the summary built is left as it was (the parity checks read it).
    assert channel["conversation"]["messages"] == [{"id": "m1"}]
