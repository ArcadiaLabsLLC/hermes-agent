"""A bounded read-only look at what one piece of running work is doing (``peek_work``), by kind."""

from __future__ import annotations

from typing import Any

from agent_runtime.running_work.running.builds.registry import BuildLogRefused, build_log_tail
from agent_runtime.running_work.running.builds.vocabulary import SOURCE_AGENT, SOURCE_ANNOUNCED, TAIL_SOURCE_TERMINAL
from agent_runtime.running_work.running.rows import _module, bounded_operator_text, _strip_ansi
from agent_runtime.running_work.running.surface import find_work_row, split_work_id
from agent_runtime.running_work.running.vocabulary import KIND_BUILD, KIND_TERMINAL, KIND_TOOL_CALL, PEEK_TAIL_LIMIT, REASON_NOT_IN_PROCESS

__layer__ = "lanes"

__all__ = ["peek_work"]


def peek_work(work_id: str) -> dict[str, Any]:
    """Bounded read-only look at what one piece of work is doing.

    Mirrors ``process_registry.poll()``'s READ side and nothing else. It must
    never mark ``_completion_consumed`` (which is what ``read_log``/``wait``
    do), and unlike ``poll`` it does not even record a poll observation: this is
    an operator surface, and letting it register as consumption would suppress
    the autonomous ``notify_on_complete`` delivery turn the agent is waiting on.

    Output buffers are process-local, so a peek from a lane that did not spawn
    the work honestly reports ``tail_available: false`` instead of an empty tail
    that would read as "no output".
    """

    kind, stable = split_work_id(work_id)
    if not kind:
        return {
            "work_id": str(work_id or ""),
            "found": False,
            "error": "malformed_work_id",
        }

    row = find_work_row(work_id)
    payload: dict[str, Any] = {
        "work_id": work_id,
        # ``work_kind``, not ``kind``: this payload is emitted through the
        # stage42 object envelope, whose own ``kind`` names the ENVELOPE shape.
        # A row-level ``kind`` here would silently overwrite it and every
        # consumer branching on envelope kind would mis-route the response.
        "work_kind": kind,
        "found": row is not None,
        "row": row,
        "tail_available": False,
        "tail": "",
        "tail_limit": PEEK_TAIL_LIMIT,
        "consumed": False,
    }
    if row is None:
        return payload

    peeker = _PEEKERS.get(kind)
    if peeker is None:
        # Every other kind reports progress, not output: the row already carries the
        # whole readable truth (status, elapsed, in_tool, seconds_since_progress).
        payload["tail_reason"] = "no_output_stream"
        return payload
    return peeker(payload, row, stable)


def _peek_tail(text: str) -> str:
    """The masked, whitespace-collapsed LAST ``PEEK_TAIL_LIMIT`` characters.

    Masked before it is bounded, and bounded from the END: a mask that lengthens the text
    (``KEY=v`` ⇒ ``KEY: [redacted]``) must cost the oldest output, never the newest line; the
    masked window is twice the tail so a secret cut at the window's edge falls outside the tail.
    """

    window = text[-PEEK_TAIL_LIMIT * 2:]
    masked = bounded_operator_text(window, limit=len(window) * 2 + 32)
    return masked[-PEEK_TAIL_LIMIT:]


def _peek_terminal(payload: dict[str, Any], session_id: str) -> dict[str, Any]:
    """A background process's rolling buffer, read under its own lock — no consumption."""

    registry = _module("terminal_backends.process_registry")
    if registry is None:
        payload["tail_reason"] = REASON_NOT_IN_PROCESS
        return payload
    try:
        session = registry.process_registry.get(session_id)
    except Exception:
        session = None
    if session is None:
        payload["tail_reason"] = "session_not_in_registry"
        return payload
    try:
        # Read the rolling buffer directly under the session's own lock.
        # No reconcile, no consumption flag, no state transition.
        with session._lock:  # the buffer's only guard
            buffered = session.output_buffer or ""
        tail = _strip_ansi(buffered)[-PEEK_TAIL_LIMIT:]
    except Exception as exc:
        payload["tail_reason"] = f"buffer_unreadable:{type(exc).__name__}"
        return payload
    payload["tail_available"] = True
    payload["tail"] = _peek_tail(tail)
    payload["truncated"] = len(buffered) > PEEK_TAIL_LIMIT
    return payload


def _peek_build(payload: dict[str, Any], row: dict[str, Any], stable: str) -> dict[str, Any]:
    """A build's output, by source: an agent build IS a terminal process, so its buffer;
    an announced build's writer-declared ``log_path`` tail (else the record's own ``tail``);
    a detected build has no output hermes can see. ``tail_source`` names which was read."""

    source, _sep, ident = stable.partition(":")
    if source == SOURCE_AGENT:
        payload["tail_source"] = TAIL_SOURCE_TERMINAL
        return _peek_terminal(payload, ident)
    if source != SOURCE_ANNOUNCED:
        payload["tail_reason"] = "no_output_stream"
        return payload
    from agent_runtime.running_work.running.builds.control import announced_record

    record = announced_record(row)
    if record is None:
        payload["tail_reason"] = "build_record_unreadable"
        return payload
    try:
        text, truncated, origin = build_log_tail(record, limit=PEEK_TAIL_LIMIT)
    except BuildLogRefused as refused:
        payload["tail_reason"] = str(refused)
        return payload
    payload["tail_source"] = origin
    payload["tail_available"] = True
    payload["tail"] = _peek_tail(_strip_ansi(text))
    payload["truncated"] = truncated
    return payload


def _live_tool_call(row: dict[str, Any]) -> Any:
    """The ``LiveToolCall`` a ``tool_call`` row names, or None when not live here."""

    from agent_runtime.chat_turn import live_turn_view

    parent = str(row.get("parent_work_id") or "")
    turn_id = parent.partition(":")[2]
    view = live_turn_view(turn_id)
    if view is None:
        return None
    call_id = str(row.get("tool_call_id") or "")
    return next((call for call in view.tools if call.call_id == call_id), None)


def _peek_tool_call(payload: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    """RW2: the foreground command's own output tail, read-only, bounded."""

    try:
        call = _live_tool_call(row)
    except Exception as exc:
        payload["tail_reason"] = f"live_turn_unreadable:{type(exc).__name__}"
        return payload
    command = getattr(call, "foreground", None)
    if command is None:
        # Ended between the row and the peek, or executing in another process.
        payload["tail_reason"] = "command_not_live"
        return payload
    buffered = _strip_ansi(command.tail or "")
    payload["tail_available"] = True
    payload["tail"] = _peek_tail(buffered)
    payload["truncated"] = command.output_chars > PEEK_TAIL_LIMIT
    payload["seconds_since_output"] = command.seconds_since_output
    return payload



#: The kinds whose peek reads OUTPUT, each ``(payload, row, stable) -> payload``; every other
#: kind answers ``no_output_stream``. Late-bound so a test may patch one reader by name.
_PEEKERS = {
    KIND_TERMINAL: lambda payload, row, stable: _peek_terminal(payload, stable),
    KIND_TOOL_CALL: lambda payload, row, stable: _peek_tool_call(payload, row),
    KIND_BUILD: lambda payload, row, stable: _peek_build(payload, row, stable),
}
