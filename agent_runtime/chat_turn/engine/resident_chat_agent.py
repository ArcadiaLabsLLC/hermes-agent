"""Reset a resident persona chat agent's turn-local state between turns, keeping its conversation.

Holds ``_prepare_resident_persona_chat_agent`` (before a turn: the turn's values in, the per-turn counters and handles
reset) and ``_finish_resident_persona_chat_agent`` (after a turn: every turn-local handle detached).
"""

from __future__ import annotations

from typing import Any

__layer__ = "models"
__all__ = ["_finish_resident_persona_chat_agent", "_prepare_resident_persona_chat_agent"]

def _prepare_resident_persona_chat_agent(agent: Any, turn_state: dict[str, Any]) -> None:
    """Refresh turn-scoped state without erasing native compressor memory.

    ``turn_state`` is the per-turn values resolved from the REQUEST (see
    ``_execute_agent_run``), not read back off a freshly constructed agent. That
    distinction is the whole of T3: the seven values below are the only thing a
    resident actor ever wanted from the candidate, and building a ~1.5 s agent to
    carry them across — then discarding it — was the cost of the warm lane.
    """

    for name, value in turn_state.items():
        if hasattr(agent, name):
            setattr(agent, name, value)
    for name in (
        "session_prompt_tokens", "session_completion_tokens", "session_total_tokens",
        "session_api_calls", "session_input_tokens", "session_output_tokens",
        "session_cache_read_tokens", "session_cache_write_tokens",
        "session_reasoning_tokens", "session_estimated_cost_usd", "_api_call_count",
    ):
        if hasattr(agent, name):
            setattr(agent, name, 0.0 if name.endswith("cost_usd") else 0)
    for name, value in (
        ("_stream_callback", None), ("_interrupt_requested", False),
        ("_interrupt_reason", None), ("_current_api_request_id", ""),
        ("_current_turn_id", None), ("_current_task_id", None),
    ):
        if hasattr(agent, name):
            setattr(agent, name, value)


def _finish_resident_persona_chat_agent(agent: Any) -> None:
    """Detach every turn-local handle while preserving conversation state."""

    for name in (
        "status_callback",
        "tool_progress_callback",
        "tool_start_callback",
        "tool_complete_callback",
        "clarify_callback",
        "_stream_callback",
    ):
        if hasattr(agent, name):
            setattr(agent, name, None)
    for name, value in (
        ("_interrupt_requested", False),
        ("_interrupt_reason", None),
        ("_current_api_request_id", ""),
        ("_current_turn_id", None),
        ("_current_task_id", None),
        ("_persona_chat_client_message_id", None),
        ("_persona_chat_turn_id", None),
        ("_pending_cli_user_message", None),
    ):
        if hasattr(agent, name):
            setattr(agent, name, value)
