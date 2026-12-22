"""The chat progress sink: records a chat turn's sanitized tool and progress events and forwards them live."""

from __future__ import annotations

from typing import Any, Callable
import logging

from hermes_time import now

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, EventPayloadTooLarge
from agent_runtime.agents.identity.progress_payload import safe_progress_payload

__layer__ = "lanes"

__all__ = ["ChatProgressSink", "append_bounded_event", "reasoning_row_id"]

_logger = logging.getLogger(__name__)


_CHAT_TRACE_EVENT_TYPES = {"run.tool.started", "run.tool.finished", "run.progress"}
# run.progress payloads that carry one of these keys are real signal (a tool
# step, a command, dev work, or a reasoning summary). Bare "Run progress update"
# rows are dropped so the operator-channel Trace lane stays meaningful, not noisy.
_CHAT_PROGRESS_SIGNAL_KEYS = (
    "tool_name", "tool", "command_label", "reasoning_summary",
    "changed_files", "patch_summary", "code_summary", "file_summary",
)
class ChatProgressSink:
    """Record redaction-safe tool/progress trace events for a conversational
    (non-task) persona chat turn.

    An operator chat turn runs free of
    the retired task/decision pipeline, so there is no
    run row to update and no ``task_id`` to key on. Events are appended to the
    :class:`EventLog` keyed on ``session_id`` + ``persona_id`` instead, which is
    exactly what :func:`persona_chat_trace_summary` scans to surface chat-turn
    tool calls in the Mission Control operator channel's Trace lane.

    Payloads are sanitized through the same :func:`safe_progress_payload`
    redaction boundary the task lane uses, and every emit is best-effort: a
    telemetry failure must never break the operator's chat reply.
    """

    def __init__(
        self,
        *,
        session_id: str,
        persona_id: str | None,
        run_id: str | None = None,
        turn_id: str | None = None,
        event_log: EventLog | None = None,
    ):
        self.session_id = session_id
        self.persona_id = persona_id
        self.run_id = run_id
        # Turn key (the operator's client_message_id token): stamped on every
        # event so downstream projections carry ONE reconciliation identity for
        # the whole turn instead of clients matching rows by content.
        self.turn_id = turn_id
        self.event_log = event_log or EventLog()
        #: EventLog appends that failed.
        self.lost_appends = 0
        # Per-turn ordinal for reasoning summaries (see `_stamp_reasoning_id`).
        self._reasoning_count = 0

    def emit(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        try:
            if event_type not in _CHAT_TRACE_EVENT_TYPES:
                return
            payload = payload or {}
            if event_type == "run.progress" and self._progress_consumed(payload):
                return
            safe_payload = safe_progress_payload(event_type, payload)
            self._stamp_reasoning_id(safe_payload)
            if not self.session_id:
                return
            try:
                append_bounded_event(
                    self.event_log,
                    Event(
                        ts=now(),
                        type=event_type,
                        task_id=None,
                        run_id=self.run_id,
                        persona_id=self.persona_id,
                        payload=safe_payload,
                        session_id=self.session_id,
                        turn_id=self.turn_id,
                    ),
                )
            except Exception as exc:
                # A row that never persisted is counted and receipted, never silent.
                self.lost_appends += 1
                _logger.warning(
                    "chat_trace_append_lost turn_id=%s event=%s reasoning_id=%s error=%s lost=%d",
                    self.turn_id, event_type, safe_payload.get("reasoning_id"),
                    type(exc).__name__, self.lost_appends,
                )
        except Exception:
            return

    def _progress_consumed(self, payload: dict[str, Any]) -> bool:
        """True for a ``run.progress`` payload that is no trace row: a phase-timing marker, a compaction edge, a
        provider retry wait (the gateway's own events tell those live), or one that says nothing."""

        from agent_runtime.observability import CONVERSATION_MARKER_STEPS, compaction_state
        from agent_runtime.providers import PROVIDER_RETRY_WAIT_PHASE

        return ((payload.get("phase") == "timing" and payload.get("step") in CONVERSATION_MARKER_STEPS) or compaction_state(payload) is not None
                or payload.get("phase") == PROVIDER_RETRY_WAIT_PHASE or not _chat_progress_has_signal(payload))

    def _stamp_reasoning_id(self, safe_payload: dict[str, Any]) -> None:
        """Mint the stable id one reasoning summary carries live AND stored.

        The launcher pairs a live ``reasoning.summary`` frame with its stored
        Thinking row by this KEY, never by position (owner ruling 2026-10-03,
        same pattern as message client ids and ``tool_call_id``). It is minted
        HERE because this sink is the one site that both forwards the frame
        (``on_trace``) and persists the row (the EventLog append), and it is
        stamped on the very dict both of them receive, so the two copies cannot
        disagree. The ordinal advances once per summary that survives this
        sink's redaction, BEFORE anything downstream can drop the row: a failed
        append, the trace projection's secret filter, the conversation's repeat
        dedupe and the tail/cap trims all lose rows, and every one of them
        leaves a GAP in the ordinals — a surviving row keeps its id.
        """

        text = safe_payload.get("reasoning_summary")
        if not isinstance(text, str) or not text.strip() or text == "_thinking":
            return
        self._reasoning_count += 1
        safe_payload["reasoning_index"] = self._reasoning_count
        safe_payload["reasoning_id"] = reasoning_row_id(self.turn_id, self._reasoning_count)

    def callback(self) -> Callable[[dict[str, Any]], None]:
        """Adapter matching the runner's ``progress_callback`` contract."""

        def _emit(payload: dict[str, Any]) -> None:
            self.emit(str(payload.get("type", "run.progress")), payload)

        return _emit


def reasoning_row_id(turn_id: str | None, index: int) -> str:
    """``<turn_id>_reasoning_<n>`` — the one spelling of a Thinking row's id.

    Unique within a turn (``n`` is the sink's 1-based per-turn ordinal) and the
    same spelling the live frame's ``id`` carried before it was persisted, so a
    launcher that already keys the live row on ``id`` keeps working.
    """

    return f"{turn_id or 'turn'}_reasoning_{index}"


def _chat_progress_has_signal(payload: dict[str, Any]) -> bool:
    return any(payload.get(key) for key in _CHAT_PROGRESS_SIGNAL_KEYS)


def append_bounded_event(event_log: EventLog, event: Event) -> None:
    """Append, degrading oversized payloads instead of silently dropping them.

    The operator detail fields (``tool_result`` / ``output`` / ``tool_input`` /
    ``dispatch_order`` / ``todo_state``) are the variable-size fields that can
    push a payload past the 4KB event cap; a too-large event previously vanished
    into the sink's bare except. Shed them largest-and-least-critical first so
    the tool row itself (command, target, status, files, the ``→ target`` chip)
    always survives. If the row is still too large after all five, the final
    append re-raises to the sink's best-effort boundary (unchanged terminal
    behavior).
    """

    try:
        event_log.append(event)
        return
    except EventPayloadTooLarge:
        payload = dict(event.payload or {})
    for drop_key, marker in (
        ("tool_result", "tool_result_truncated"),
        ("output", "output_truncated"),
        ("tool_input", "tool_input_truncated"),
        ("dispatch_order", "dispatch_order_truncated"),
        # Last: the live frame already carried the plan (``on_trace`` runs before
        # this append), so only the trace row loses it, and only when nothing else fit.
        ("todo_state", "todo_state_truncated"),
    ):
        if drop_key not in payload:
            continue
        payload.pop(drop_key, None)
        payload[marker] = True
        try:
            event_log.append(_rebuild_event_payload(event, payload))
            return
        except EventPayloadTooLarge:
            continue
    event_log.append(_rebuild_event_payload(event, payload))


def _rebuild_event_payload(event: Event, payload: dict[str, Any]) -> Event:
    return Event(
        ts=event.ts,
        type=event.type,
        task_id=event.task_id,
        run_id=event.run_id,
        persona_id=event.persona_id,
        payload=payload,
        session_id=event.session_id,
        turn_id=event.turn_id,
    )
