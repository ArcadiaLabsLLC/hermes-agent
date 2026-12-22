"""h-think-tokens: a turn's reasoning token count and reasoning time reach the Thinking row.

The chain, each link driven for real:

    stream_gap_receipt (per request)  -> TurnReasoning tally on the agent (per turn)
    runner result ``reasoning_window`` -> persona_runtime stores ONE turn-end event
                                        (ChatProgressSink.record_reasoning_usage)
    trace projection folds it onto the turn's Thinking rows -> the conversation's
    ``thinking_summary`` messages (history replay)
    handler: ``turn.end`` frame, ``chat.final`` and the durable turn record.

Absent usage -> the fields are ABSENT everywhere; a reported zero stays ``0``.
"""

from __future__ import annotations

from types import SimpleNamespace


from agent_runtime.observability import StreamGapReceipt, TurnReasoning, bind_turn_reasoning, observe_stream_event

# --------------------------------------------------------------------------- #
# 1. The receipt window -> the turn tally                                      #
# --------------------------------------------------------------------------- #
class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _completed(reasoning):
    usage = {"output_tokens": 90}
    if reasoning is not None:
        usage["output_tokens_details"] = {"reasoning_tokens": reasoning}
    return {"type": "response.completed", "response": {"usage": usage}}


def _request(agent, clock, *, reasoning, reply_kind="response.output_text.delta", gap_s=1.5,
             terminal=True):
    """One streamed request: created, reasoning frames, the first reply output, terminal."""

    agent._hermes_stream_gap_receipt = StreamGapReceipt(clock=clock, probe_factory=None)
    observe_stream_event(agent, {"type": "response.created"})
    clock.now += gap_s / 2
    observe_stream_event(agent, {"type": "response.reasoning_summary_text.delta", "delta": "hmm"})
    clock.now += gap_s / 2
    observe_stream_event(agent, {"type": reply_kind, "delta": "Hi"})
    clock.now += 0.25
    if terminal:
        observe_stream_event(agent, _completed(reasoning))


def test_one_request_reports_tokens_and_first_event_to_first_text():
    agent, clock = SimpleNamespace(), _Clock()
    with bind_turn_reasoning(agent) as tally:
        _request(agent, clock, reasoning=42)
    assert tally.fields() == {"reasoning_tokens": 42, "reasoning_ms": 1500}
    assert not hasattr(agent, "_hermes_turn_reasoning")


def test_a_tool_round_and_the_reply_round_are_summed():
    agent, clock = SimpleNamespace(), _Clock()
    with bind_turn_reasoning(agent) as tally:
        _request(agent, clock, reasoning=30, reply_kind="response.function_call_arguments.delta", gap_s=1.0)
        _request(agent, clock, reasoning=12, gap_s=0.5)
    assert tally.fields() == {"reasoning_tokens": 42, "reasoning_ms": 1500}


def test_an_abandoned_attempt_is_not_counted():
    agent, clock = SimpleNamespace(), _Clock()
    with bind_turn_reasoning(agent) as tally:
        _request(agent, clock, reasoning=99, terminal=False)
        _request(agent, clock, reasoning=5, gap_s=0.2)
    assert tally.fields() == {"reasoning_tokens": 5, "reasoning_ms": 200}


def test_no_reported_count_is_absent_and_a_reported_zero_is_zero():
    agent, clock = SimpleNamespace(), _Clock()
    with bind_turn_reasoning(agent) as tally:
        _request(agent, clock, reasoning=None)
    assert tally.fields() == {}
    with bind_turn_reasoning(agent) as tally:
        _request(agent, clock, reasoning=0, gap_s=0.1)
    assert tally.fields() == {"reasoning_tokens": 0, "reasoning_ms": 100}
    assert TurnReasoning().fields() == {}


def test_generic_provider_usage_reports_reasoning_without_fabricating_time():
    from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_conversation_with_usage_ledger
    from agent_runtime.chat_turn import record_usage
    def run(**kwargs):
        record_usage({"reasoning_tokens": 17})
        record_usage({"reasoning_tokens": 24})
        return {}
    result = _run_conversation_with_usage_ledger(SimpleNamespace(run_conversation=run), {})
    assert result["reasoning_tokens"] == 41
    assert result["reasoning_window"] == {"reasoning_tokens": 41}
    assert "reasoning_ms" not in result["reasoning_window"]
