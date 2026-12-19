"""The chat progress sink: records a chat turn's sanitized tool and progress events and forwards them live."""

from __future__ import annotations

from typing import Any, Callable
import logging
import re

from hermes_time import now

from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event, EventPayloadTooLarge
from agent_runtime.observability import REASONING_USAGE_STEP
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
# A phase-timing marker's status is a bare state token ("reached"), never
# prose. Anything else is dropped rather than truncated — see
# ChatProgressSink._forward_phase_timing_marker.
_MARKER_STATUS_RE = re.compile(r"[a-z_]{1,32}")


class ChatProgressSink:
    """Record redaction-safe tool/progress trace events for a conversational
    (non-task) persona chat turn.

    There is no backing :class:`AgentRun`: an operator chat turn runs free of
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
        before_first_trace: Callable[[dict[str, Any]], None] | None = None,
        on_trace: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.session_id = session_id
        self.persona_id = persona_id
        self.run_id = run_id
        # Turn key (the operator's client_message_id token): stamped on every
        # event so downstream projections carry ONE reconciliation identity for
        # the whole turn instead of clients matching rows by content.
        self.turn_id = turn_id
        self.event_log = event_log or EventLog()
        self.before_first_trace = before_first_trace
        self.on_trace = on_trace
        self._did_emit_first_trace = False
        #: EventLog appends that failed after the live frame was forwarded.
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
                if self.on_trace is not None:
                    self.on_trace(safe_payload)
                return
            # before_first_trace is the operator-channel "agent started tool
            # work" hook (the mission-chat handler persists an acknowledgment
            # row from it). Latch it on the first REAL tool start only: a
            # reasoning-summary run.progress event also reaches this sink (it
            # belongs in the Trace lane), and latching on it persisted a
            # canned "I'll check that now…" row on every tool-less chat turn —
            # a phantom transcript row with no client_message_id that popped
            # in above the streamed reply at snapshot reconcile and made the
            # console order jump.
            if not self._did_emit_first_trace and event_type == "run.tool.started":
                self._did_emit_first_trace = True
                if self.before_first_trace is not None:
                    self.before_first_trace(safe_payload)
            if self.on_trace is not None:
                self.on_trace(safe_payload)
            self._mirror_tool_line(event_type, safe_payload)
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
                # The live frame already went out (``on_trace`` above); a row
                # that streamed and never persisted is counted and receipted,
                # never silent.
                self.lost_appends += 1
                _logger.warning(
                    "chat_trace_append_lost turn_id=%s event=%s reasoning_id=%s error=%s lost=%d",
                    self.turn_id, event_type, safe_payload.get("reasoning_id"),
                    type(exc).__name__, self.lost_appends,
                )
        except Exception:
            return

    def _progress_consumed(self, payload: dict[str, Any]) -> bool:
        """True when a ``run.progress`` payload ends here: forwarded by a bypass, or dropped.

        The consumers run in table order and the first that takes the payload
        stops the walk; a payload none of them takes is an ordinary trace row.
        """

        consumers: tuple[Callable[[dict[str, Any]], bool], ...] = (
            self._forward_phase_timing_marker,
            self._forward_compaction_state,
            self._forward_provider_retry_wait,
            lambda raw: not _chat_progress_has_signal(raw),  # nothing worth a trace row: drop
        )
        return any(consume(payload) for consume in consumers)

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

    def _forward_phase_timing_marker(self, payload: dict[str, Any]) -> bool:
        """Pass a turn's phase-timing marker through to the trace OBSERVER only.

        Returns True when the payload was a marker and this sink has finished
        with it (the caller must then stop), False for every ordinary payload.

        **Why this bypass exists.** The mission-chat handler's phase marks
        (``agent_runtime/chat_turn/engine/mission_chat_phases.py``) include one — the
        conversation loop's ``request_assembled`` dispatch instant — that the
        loop cannot take itself: it lives a layer below the harness and has no
        access to the turn's ``TurnPhaseMarks``. It announces the instant on the
        progress callback instead, and on this lane that callback IS this sink.
        A timing marker names an instant; it carries no ``tool_name``, no
        ``command_label``, no summary of work, so ``_chat_progress_has_signal``
        below correctly judged it Trace-lane noise and dropped it — which also
        dropped the mark. Live proof: every mission-chat turn record written
        through 2026-08-23 lacks ``request_assembled`` while the marker fired on
        every turn.

        **What it deliberately does NOT do.** The marker is an instrument, not
        an event: it is not appended to the :class:`EventLog`, does not latch
        ``before_first_trace``, and is not mirrored into the live chat log. The
        Trace-lane rule stated at :data:`_CHAT_PROGRESS_SIGNAL_KEYS` therefore
        stays exactly true — no operator-visible row is added by this path.

        **Redaction.** Nothing from the payload is forwarded verbatim except a
        ``step`` that has just been matched against the closed set of marker
        steps, and a ``status`` that must be a short bare token. There are no
        free-text fields on the forwarded shape at all (the producer's fixed
        ``summary`` is dropped rather than carried), so this bypass cannot
        become a hole in the redaction boundary the rest of ``emit`` enforces.
        """

        from agent_runtime.chat_turn import PHASE_TIMING_PHASE, phase_timing_marker_step

        step = phase_timing_marker_step(payload)
        if step is None:
            return False
        if self.on_trace is None:
            return True
        marker: dict[str, Any] = {
            "type": "run.progress",
            "phase": PHASE_TIMING_PHASE,
            "step": step,
        }
        status = payload.get("status")
        if isinstance(status, str) and _MARKER_STATUS_RE.fullmatch(status):
            marker["status"] = status
        self.on_trace(marker)
        return True

    def _forward_compaction_state(self, payload: dict[str, Any]) -> bool:
        """Pass a compaction lifecycle edge to the live stream only (True when it was one).

        Like the timing marker above: no EventLog row, no first-trace latch, and only
        the closed-set ``step`` crosses, so the redaction boundary holds.
        """

        from agent_runtime.observability import COMPACTION_PHASE, compaction_state

        state = compaction_state(payload)
        if state is None:
            return False
        if self.on_trace is not None:
            self.on_trace({"type": "run.progress", "phase": COMPACTION_PHASE, "step": state})
        return True

    def _forward_provider_retry_wait(self, payload: dict[str, Any]) -> bool:
        """Pass a provider retry wait to the live stream only (True when it was one).

        Like the compaction edge above: no EventLog row, no first-trace latch, and only the
        closed set ``provider_retry_wait.safe_provider_retry_wait`` admits crosses.
        """

        from agent_runtime.providers import PROVIDER_RETRY_WAIT_PHASE, safe_provider_retry_wait

        if not isinstance(payload, dict) or payload.get("phase") != PROVIDER_RETRY_WAIT_PHASE:
            return False
        safe = safe_provider_retry_wait(payload)
        if safe is not None and self.on_trace is not None:
            self.on_trace(safe)
        return True

    def _mirror_tool_line(self, event_type: str, safe_payload: dict[str, Any]) -> None:
        """Mirror tool starts/finishes into the session's live chat log.

        The EventLog rows above are the authority; this is the greppable
        companion. A head agent tailing
        ``<head-home>/chat_live_logs/<session_id>.jsonl`` needs "what is this
        teammate doing right now" in the SAME stream as the messages — otherwise
        a long mid-task turn reads as silence. Compact by design (tool + status,
        no payload) so the mirror stays a transcript, not a second event log.

        Best effort, and deliberately ahead of the EventLog append so a mirror
        problem can never be mistaken for — or caused by — an event problem.
        """

        if event_type not in {"run.tool.started", "run.tool.finished"}:
            return
        try:
            from agent_runtime.chats import record_chat_tool

            record_chat_tool(
                session_id=self.session_id,
                tool=safe_payload.get("tool_name") or safe_payload.get("tool"),
                status=safe_payload.get("status")
                or ("started" if event_type.endswith("started") else "finished"),
                turn_id=self.turn_id,
            )
        except Exception:
            return
        return

    def record_reasoning_usage(self, fields: dict[str, Any] | None) -> None:
        """Store the turn's ``reasoning_tokens`` / ``reasoning_ms`` as ONE event, at turn end.

        The Thinking rows are appended while the model streams; the counts exist
        only once the provider's usage block arrives, so they cannot ride those
        rows without delaying them. This is the one update instead: a
        ``run.progress`` event with step ``reasoning_usage`` that the trace
        projection folds onto the turn's Thinking rows
        (``persona_chat_history.trace``). Appended straight to the log: it is no
        live frame (the ``turn.end`` frame carries the counts) and no trace
        payload of the handler's. Nothing is written when the provider reported
        no count (``fields`` empty). Best-effort, like every sink write.
        """

        try:
            if not fields or not self.session_id:
                return
            safe = safe_progress_payload(
                "run.progress",
                {
                    "type": "run.progress", "phase": "thinking_process", "step": REASONING_USAGE_STEP,
                    "status": "completed", "summary": "Agent thinking process usage", **fields,
                },
            )
            if safe.get("reasoning_tokens") is None:
                return
            append_bounded_event(
                self.event_log,
                Event(
                    ts=now(),
                    type="run.progress",
                    task_id=None,
                    run_id=self.run_id,
                    persona_id=self.persona_id,
                    payload=safe,
                    session_id=self.session_id,
                    turn_id=self.turn_id,
                ),
            )
        except Exception:
            return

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
