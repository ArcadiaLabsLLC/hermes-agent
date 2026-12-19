"""What a chat turn streams: the protocol-v2 chat frame writer ``ChatProtocolV2Emitter``.

The turn's only frame channel: turn start and end, reply segments, tool elements, reasoning,
compaction and retry-wait frames, spoken sentences and the pre-trace ack. The turn's event-log
publishes and its terminal payload exit are ``persona_chat_events``.

This module keeps the one frame writer, the turn's lifecycle and the progress dispatch; the class
is composed from its parts: reply segments (``chat_frame_text``), side frames
(``chat_frame_side_frames``) and tool elements (``chat_frame_tools``).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Callable, Final, Mapping
import json
import sys
import time
import uuid
from agent_runtime.vocabulary import elapsed_ms
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.observability import compaction_state
from agent_runtime.chat_turn.engine.chat_frame_side_frames import ChatFrameSideFrames
from agent_runtime.chat_turn.engine.chat_frame_text import ChatFrameTextSegments
from agent_runtime.chat_turn.engine.chat_frame_tools import ChatFrameToolElements
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import safe_handler_anchor
from agent_runtime.chat_turn.engine.mission_chat_turns.records import turn_counts
from agent_runtime.providers import safe_provider_retry_wait
from agent_runtime.chat_turn.engine.tool_heartbeat import ToolHeartbeat

__layer__ = "stores"
__all__ = ["ChatProtocolV2Emitter"]


def _emit_chat_frame(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


# Streamed delta chunks arrive far faster than the turn store can absorb full
# locked rewrites (O(file size) per persist). Delta-driven on_update flushes
# are therefore debounced to at most one per interval; segment boundaries,
# tool events, and the handler-owned write-ahead/terminal persists stay
# immediate and unthrottled.
_CHAT_TURN_INCREMENTAL_FLUSH_INTERVAL_SECONDS = 0.25


class ChatProtocolV2Emitter(ChatFrameTextSegments, ChatFrameSideFrames, ChatFrameToolElements):
    """Mission Control chat stream protocol v2 — the ONLY delta wire shape.

    C8 retired the legacy ``chat.delta`` lane (ruling 0: one shape per token);
    callers still emit the terminal ``chat.final`` envelope themselves. These
    v2 frames carry the one ordering authority: ``turn_id`` (the turn anchor,
    minted from ``client_message_id``) plus a per-turn element ``seq``.
    """

    def __init__(
        self,
        *,
        turn_id: str | None,
        client_message_id: str | None,
        on_update=None,
        emit_frames: bool = True,
        prepare_spoken_reply: bool = False,
        clock=time.monotonic,
        turn_phases=None,
        defer_start=False,
    ):
        import contextvars as _contextvars
        import threading as _threading

        safe_turn = safe_assignment_token(turn_id) or f"turn_{uuid.uuid4().hex[:12]}"
        self.turn_id = safe_turn
        self.client_message_id = safe_assignment_text(client_message_id, limit=200) or None
        self._on_update = on_update
        self._emit_frames = bool(emit_frames)
        self._spoken = None
        if self._emit_frames and prepare_spoken_reply:
            from agent_runtime.speech import SpokenReply
            from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text

            self._spoken = SpokenReply(display_text=redact_persona_chat_text)
        self._sentence_index = 0
        self._spoken_lock = _threading.Lock()
        # The turn's phase timeline, or None for callers that do not keep one
        # (tests, and any future emitter user outside the chat handler). The
        # emitter takes exactly ONE mark from it — `provider_first_byte` — and
        # exports its handler wall anchor on turn.start. The name is historical and pinned (it is the
        # persisted phase key and the source of the wire's
        # `provider_first_byte_ms`): what it marks is the FIRST REPLY-TEXT
        # DELTA, which on a reasoning or tool-using turn lands well after the
        # provider's first byte (`response_headers` is the nearer stamp).
        self._turn_phases = turn_phases
        # Guard for that mark, and the reason the cost of this whole plan is
        # per-turn rather than per-token: `delta()` runs once per delta, and
        # this boolean is all it costs after the first one. `TurnPhaseMarks`
        # enforces first-mark-wins on its own side too — belt and braces,
        # because a guard at the call site is not a property anything can
        # assert, and the mark rides a worker thread.
        self._provider_first_byte_marked = False
        # Streaming deltas fire from the provider's worker thread. Under
        # `harness serve` the stdout proxy tags each line with a request-id
        # ContextVar that new threads do NOT inherit, so frames written from
        # the worker thread went out with id=null and the Launcher's
        # per-request frame router dropped them — the console showed nothing
        # until turn end. Capture the request context here (handler thread,
        # request id set) and emit every frame inside it; the lock keeps the
        # single Context from being entered concurrently (RuntimeError).
        self._turn_context = _contextvars.copy_context()
        self._emit_lock = _threading.Lock()
        self._sequence_lock = _threading.Lock()
        # Debounce bookkeeping only — element timing fields keep using
        # time.monotonic directly so an injected test clock cannot skew them.
        self._clock = clock
        self._last_on_update_flush: float | None = None
        self._finishing = False
        self._finished = False
        self._seq = 0
        # The FRAME ordinal, distinct from the element ``seq`` above: every frame
        # this emitter writes carries the next ``frame_seq`` (1, 2, 3 … per turn,
        # assigned under the emit lock in write order), so a consumer drops a
        # replayed frame by ``(turn_id, frame_seq)`` — ``seq`` cannot do that,
        # because a segment's start, every delta and its end share one ``seq``
        # (launcher row "stream seq not per-frame", 2320bea5bd).
        self._frame_seq = 0
        self._started_at = time.monotonic()
        self._current_segment: dict[str, object] | None = None
        self._segment_count = 0
        self._tool_count = 0
        self._reasoning_count = 0
        self._compaction_state: str | None = None
        self._active_tools: dict[str, list[dict[str, object]]] = {}
        self.elements: list[dict[str, object]] = []
        # RW3: `tool.progress` beats while a tool runs — streamed turns only.
        self._heartbeat = ToolHeartbeat(self) if self._emit_frames else None
        if not defer_start:
            self.start()

    def start(self, origin=None):
        anchored_at = safe_handler_anchor(
            getattr(self._turn_phases, "anchored_at", None)
        )
        self._emit_chat_frame(
            {
                "type": "turn.start",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "client_message_id": self.client_message_id,
                **({"origin": origin} if origin else {}),
                **({"anchored_at": anchored_at} if anchored_at is not None else {}),
            }
        )

        if self._heartbeat is not None:
            self._heartbeat.ensure_running()

    @property
    def provider_first_byte_seen(self) -> bool:
        """True once a provider reply delta reached this emitter: positive evidence
        that the request was dispatched, read by the settle's dispatch classifier."""

        return self._provider_first_byte_marked

    def progress(self, payload: dict[str, object] | None) -> None:
        if not isinstance(payload, dict):
            return
        event_type = str(payload.get("type") or "run.progress")
        if event_type == "run.progress" and payload.get("step") == "reasoning_summary":
            # Not a tool element and not a segment boundary: the thinking
            # callback can fire while answer text streams, and ending the
            # segment here would split one reply into two.
            self._reasoning_summary(payload)
            return
        if event_type == "run.progress" and compaction_state(payload) is not None:
            self._compaction(compaction_state(payload))
            return
        retry_wait = safe_provider_retry_wait(payload) if event_type == "run.progress" else None
        if retry_wait is not None:
            self._provider_retry_wait(retry_wait)
            return
        handler = _PROGRESS_EVENTS.get(event_type)
        if handler is None:
            return
        # A tool start: the segment before it is stored as the tool-call row the run named.
        self.end_segment(state="settled", row_id=payload.get("said_row_id"))
        handler(self, payload)
        self._notify_update()

    def finish(
        self,
        *,
        state: str,
        visible_reply: str = "",
        input_tokens: object = None,
        output_tokens: object = None,
        total_tokens: object = None,
        reasoning: dict[str, int] | None = None,
        row_ids: dict[str, str] | None = None,
        origin: dict[str, str] | None = None,
    ) -> None:
        # ``row_ids`` names the turn's stored rows as the history read keys them (``person_row_id``,
        # ``reply_row_id``; RT-FU-EVERY-LIVE-CHAT-EVENT-NAMES-THE-STORED-ROW-IT-BECOMES), absent when not stored.
        # ``reasoning`` is the turn's ``reasoning_tokens`` / ``reasoning_ms``
        # (h-think-tokens): additive keys on ``turn.end``, the live half of the
        # one turn-end update -- the Thinking frames went out before the
        # provider's usage block existed. Absent when the provider reported none.
        # Idempotent: a crash-path caller may reach finish() after the success
        # path already finished — a second turn.end frame would corrupt the
        # stream protocol. on_update is suppressed for the whole finish window:
        # the caller's terminal persist is the single settling write, and an
        # extra incremental "running" persist here would race it.
        if self._finished:
            return
        self._finished = True
        self._finishing = True
        if self._heartbeat is not None:
            self._heartbeat.stop()
        try:
            # MUTATION: drop row_id here and test_a_said_thing_before_a_tool_names_its_stored_row reds on the reply.
            self.end_segment(state="settled" if state == "completed" else state,
                             row_id=(row_ids or {}).get("reply_row_id"))
            if self._spoken is not None:
                with self._spoken_lock:
                    if state == "completed":
                        self._speak(self._spoken.finish(visible_reply))
            self._emit_chat_frame(
                {
                    "type": "turn.end",
                    "protocol_version": 2,
                    "turn_id": self.turn_id,
                    "state": state,
                    "duration_ms": elapsed_ms(self._started_at),
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                    # The record's own count (``chat_turn.turn_counts``) off the same elements the terminal
                    # write stores, so the live turn and its reload say the same numbers.
                    "counts": turn_counts(self.elements),
                    **(reasoning or {}),
                    **(row_ids or {}),
                    **({"origin": origin} if origin else {}),
                }
            )
        finally:
            self._finishing = False

    def _next_sequence(self) -> int:
        with self._sequence_lock:
            self._seq += 1
            return self._seq

    def input_position(self) -> dict[str, object]:
        """An accepted input is a real row between elements of this same turn."""
        return {"turn_id": self.turn_id, "turn_seq": self._next_sequence()}

    def _notify_update(self, *, immediate: bool = True) -> None:
        # Debounced (immediate=False) callers are the streamed-delta path:
        # they flush at most once per interval. Segment boundaries and tool
        # events flush immediately — they are rare and carry the trace
        # visibility operators debug from. A delta suppressed here is never
        # lost: `elements` accumulates in place, so the next flush of any
        # flavor (interval, boundary, tool, terminal) carries the full text.
        if self._on_update is None or self._finishing:
            return
        now = self._clock()
        if not immediate:
            last = self._last_on_update_flush
            if last is not None and (now - last) < _CHAT_TURN_INCREMENTAL_FLUSH_INTERVAL_SECONDS:
                return
        self._last_on_update_flush = now
        try:
            self._on_update(self)
        except Exception:
            pass

    def ack(self, trace_payload: dict | None) -> None:
        """Presentation-only pre-trace acknowledgment frame (C8).

        The moment the model commits to a tool path, the console gets a typed
        ``turn.ack`` v2 frame carrying the canned "about to work" copy. It is
        NEVER durable: not an element, not a turn-store flush, not a SessionDB
        row — live content supersedes it and replay never shows it. When
        frames are suppressed (non-stream turns) this is a no-op.
        """
        if not isinstance(trace_payload, dict):
            return
        from agent_runtime.chats import pre_trace_ack_text

        self._emit_chat_frame(
            {
                "type": "turn.ack",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "text": pre_trace_ack_text(trace_payload),
            }
        )

    def _emit_chat_frame(self, payload: dict[str, object]) -> None:
        if not self._emit_frames:
            return
        with self._emit_lock:
            # stop() cannot cancel a beat already computing its frames. Fence
            # progress at the writer boundary so an in-flight beat cannot
            # escape after finish; segment/end frames must still settle.
            if self._finished and payload.get("type") in {"turn.progress", "tool.progress"}:
                return
            self._frame_seq += 1
            self._turn_context.run(_emit_chat_frame, {**payload, "frame_seq": self._frame_seq})



#: The protocol-v2 progress vocabulary: a trace payload's ``type`` -> the
#: emitter method that renders it as a tool element. Every other type is not a
#: tool element and is ignored. Dispatched through the instance, so a method
#: replaced on one emitter is the one that runs.
_PROGRESS_EVENTS: Final[Mapping[str, Callable[[ChatProtocolV2Emitter, dict[str, object]], None]]] = MappingProxyType(
    {
        "run.tool.started": lambda emitter, payload: emitter._tool_started(payload),
        "run.tool.finished": lambda emitter, payload: emitter._tool_finished(payload),
    }
)
