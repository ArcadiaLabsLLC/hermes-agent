"""A thinking summary that only repeats its reply is dropped before the trace sink streams and stores it.

Some models write a reasoning summary that is their reply again; upstream
``agent/turn_response_intake.py::_relay_thinking`` hands it on as ``reasoning.available`` after the
reply streamed. The turn's ``ReplyEcho`` heard that reply, so the profile runner's progress adapter
publishes no ``reasoning_summary`` row for it (RT-FU-A-THINKING-SUMMARY-THAT-REPEATS-THE-REPLY-IS-DROPPED).
Real reasoning still publishes. Killing mutation: ``repeats_reply`` returns False ->
``test_a_summary_that_repeats_the_streamed_reply_is_dropped`` red.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import agent.turn_response_intake as intake
from agent_runtime.chat_turn.engine.profile_runner.progress import _progress_adapter
from agent_runtime.chat_turn.engine.thinking_echo import ReplyEcho


class _Stop(Exception):
    """Raised right after the thinking relay so the test reads only that step."""


def _drive(monkeypatch, *, content: str, native: str | None) -> list[dict]:
    events: list[dict] = []
    echo = ReplyEcho()
    echo.said(content)  # the reply streamed before the intake relays its thinking
    message = SimpleNamespace(content=content, finish_reason="stop", tool_calls=None)
    monkeypatch.setattr(intake, "normalize_response_for_agent", lambda agent, response: message)
    monkeypatch.setattr(intake, "splice_provider_projection", lambda *a, **k: None)
    monkeypatch.setattr(intake, "_fire_post_api_request_hook", lambda *a, **k: None)
    import hermes_cli.observability.shared_metrics_harness as metrics
    monkeypatch.setattr(metrics, "record_reply_content", lambda *a, **k: None)

    def stop(_text):
        raise _Stop

    monkeypatch.setattr(intake, "has_incomplete_scratchpad", stop)
    agent = SimpleNamespace(
        tool_progress_callback=_progress_adapter(events.append, "run.progress", echo=echo),
        quiet_mode=True, _delegate_depth=0, _extract_reasoning=lambda _message: native,
    )
    with pytest.raises(_Stop):
        intake.normalize_model_response(
            agent, response=object(), messages=[], api_messages=[], conversation_history=[],
            api_call_count=1, api_duration=0.0, api_start_time=0.0, api_request_id=None,
            effective_task_id="t", turn_id="turn")
    return events


_LONG = "Here is the plan, step by step. " * 20


@pytest.mark.parametrize("content, native", [
    ("Here is the answer you asked for.", "Here is the answer you asked for."),
    ("Here is the answer you asked for.", "  here is the   answer\nyou asked for.  "),
    (_LONG, _LONG[:500]),
])
def test_a_summary_that_repeats_the_streamed_reply_is_dropped(monkeypatch, content, native):
    events = _drive(monkeypatch, content=content, native=native)

    assert [e for e in events if e.get("step") == "reasoning_summary"] == []


@pytest.mark.parametrize("content, native", [
    ("Here is the answer.", "Weighing the two options first."),
    ("Here is the answer you asked for.", "Here is"),
])
def test_real_reasoning_still_publishes_its_row(monkeypatch, content, native):
    events = _drive(monkeypatch, content=content, native=native)

    rows = [e for e in events if e.get("step") == "reasoning_summary"]
    assert [row["reasoning_summary"] for row in rows] == [native]
