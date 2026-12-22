"""What a chat-turn row reads of the turn's live view, one fail-safe helper each: its plan summary and its quiet time."""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"


def _plan_progress(items: Any) -> dict[str, Any] | None:
    """The live turn's plan summary, counted by the ``todo_state`` producer's own bounds; fail-safe."""

    try:
        from agent_runtime.chat_turn import todo_plan_progress

        return todo_plan_progress(items)
    except Exception:  # a cosmetic summary never breaks the row
        return None


def _turn_quiet(live: Any, current: Any) -> tuple[float | None, str | None]:
    """``(seconds since progress, tool in flight)`` for a live turn.

    Inside a foreground command the agent's own activity stamp is useless: the
    terminal wait touches it every 10 s whether or not the command prints
    anything, so a silent build would read as busy forever. There the quiet
    time is the COMMAND's — seconds since its output last grew.
    """

    if current is not None and current.foreground is not None:
        return current.foreground.seconds_since_output, current.tool_name
    return live.seconds_since_activity, (current.tool_name if current is not None else None)
