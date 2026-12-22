"""Exact Stop crosses clients without replacing the operator execution owner."""
from types import SimpleNamespace


def test_busy_refusal_carries_retry_guidance_without_admission(monkeypatch):
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_admission
    rows = []
    monkeypatch.setattr(chat_admission, "publish_persona_chat_send_refused_event", lambda **kw: None)
    send = SimpleNamespace(args=SimpleNamespace(payload_sink=rows.append),
        session_id="chat", exc=SimpleNamespace(owner="other"),
        client_message_id="unsent", normalized_persona="persona", persona_instance_id="instance")
    assert chat_admission._busy_refused(send) == 2
    row = rows[0]
    assert row["error_kind"] == "chat_busy"
    assert row["retry_after_ms"] > 0
    assert row["client_message_id"] == "unsent"
    assert "accepted" not in row
