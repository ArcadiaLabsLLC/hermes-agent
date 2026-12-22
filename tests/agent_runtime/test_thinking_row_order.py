"""A chat's stored Thinking rows pair with their live twins by ``reasoning_id``, never by position."""

from __future__ import annotations


def test_a_later_turn_repeating_an_earlier_turns_thinking_keeps_its_row():
    # The repeat dedupe is per turn: turn B thinking turn A's words is a new
    # row (its live frame pairs by reasoning_id), while a repeat inside one
    # turn still drops.
    from agent_runtime.chat_views.conversation import _dedupe_conversation_messages

    def thinking(turn_id, text, n):
        return {"kind": "thinking_summary", "turn_id": turn_id, "display_text": text,
                "reasoning_id": f"{turn_id}_reasoning_{n}"}

    kept = _dedupe_conversation_messages([
        thinking("turn-a", "Checking the runtime.", 1),
        thinking("turn-a", "Checking the runtime.", 2),
        thinking("turn-b", "Checking the runtime.", 1),
    ])
    assert [m["reasoning_id"] for m in kept] == ["turn-a_reasoning_1", "turn-b_reasoning_1"]
