"""Durable transcript outcomes and exact-turn dismissal, across a fresh read."""
from __future__ import annotations

from tests._downstream.state_db_scope import message_repository

import pytest

from agent_runtime.chat_turn import persist_mission_chat_turn
from agent_runtime.chat_views.history_messages import _conversation_history_message
from agent_runtime.chats.sessions.persona_chat_history.curation import _safe_curated_messages


class TranscriptDB:
    def __init__(self, rows):
        self.rows = rows

    @property
    def messages(self):
        return message_repository(self._rows_for)

    def _rows_for(self, session_id):
        return self.rows


def _prompt(client_id="prompt"):
    return {"id": 1, "role": "user", "content": "check the build",
            "platform_message_id": client_id, "timestamp": "2026-10-14T10:00:00Z"}


def _read(rows):
    curated, _, unread = _safe_curated_messages(TranscriptDB(rows), session_id="chat")
    assert unread is None
    return curated


@pytest.mark.parametrize(("state", "expected"), [
    ("interrupted", "interrupted"), (None, "delivered"),
])
def test_reopened_operator_row_keeps_recorded_outcome(isolate_agent_runtime_root, state, expected):
    if state:
        persist_mission_chat_turn(session_id="chat", client_message_id="prompt",
                                  turn_id="prompt", elements=[], state=state)
    operator = next(row for row in _read([_prompt()]) if row["role"] == "operator")
    message = _conversation_history_message(operator, channel_id="channel", index=0,
                                            persona_id="profile_dev", persona_instance_id="dev")
    assert message["status"] == expected
    assert message.get("settled_state") == state


def _interrupted():
    persist_mission_chat_turn(session_id="chat", client_message_id="prompt",
                              turn_id="prompt", elements=[], state="interrupted")


def test_replyless_marker_does_not_offer_a_missing_prompt(isolate_agent_runtime_root):
    _interrupted()
    marker = next(row for row in _read([]) if row.get("kind") == "turn_interrupted")
    assert "Retry the message" not in marker["text"]
    assert marker["operator_message_present"] is False
