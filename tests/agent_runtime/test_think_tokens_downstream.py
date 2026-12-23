"""A turn's reasoning tokens are the sum of its calls'."""

from __future__ import annotations

from types import SimpleNamespace


def test_a_turns_reasoning_tokens_are_its_calls_summed():
    from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_conversation_with_usage_ledger
    from agent_runtime.chat_turn import record_usage

    def run():
        record_usage({"reasoning_tokens": 17})
        record_usage({"reasoning_tokens": 24})
        return {}

    assert _run_conversation_with_usage_ledger(SimpleNamespace(run_conversation=run))["reasoning_tokens"] == 41
