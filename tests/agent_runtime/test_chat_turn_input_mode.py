"""RT-CHAT-TURN-INPUT-MODE: a spoken turn survives a restart as spoken.

``runtime.chat.message`` takes ``input_mode`` (``typed`` / ``voice``; argv ``--input-mode``), the turn's
write-ahead record stores it, and the operator's history row carries it (``persona chat history`` rows and
the operator conversation projection). Absent stays absent: a typed send adds no flag and no key.
"""

from __future__ import annotations


from agent_runtime.chat_views.history_messages import _conversation_history_message

def test_the_operator_conversation_projection_carries_input_mode():
    """Mutation: drop the carry in ``history_messages._carry_retry_lineage`` -> red."""
    message = _conversation_history_message(
        {"id": "op-cm-voice", "role": "operator", "text": "spoken", "timestamp": "2026-11-03T10:00:00+00:00",
         "redaction_status": "safe", "client_message_id": "cm-voice", "input_mode": "voice"},
        channel_id="chan-1", index=0, persona_id="neko", persona_instance_id="personainst_neko", display_names={})
    assert message is not None and message["input_mode"] == "voice"
