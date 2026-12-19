"""A chat turn's reply text: the segment start, delta and end frames and the spoken sentences they feed."""

from __future__ import annotations

import time
from agent_runtime.vocabulary import elapsed_ms, now_iso_micro
from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "stores"
__all__ = ["ChatFrameTextSegments"]


class ChatFrameTextSegments:
    """The reply-text part of ``ChatProtocolV2Emitter``: opens, grows and closes the turn's segments."""

    def first_reply_text(self, delta: str | None) -> None:
        """Mark ``provider_first_byte`` on the turn's FIRST reply-text delta; nothing else.

        Not the provider's first byte, whatever the phase key says: reasoning,
        tool calls and response headers all precede it. This is the earliest
        REPLY site the turn owns. An empty delta is not reply text.

        The whole of :meth:`delta`'s timing duty, split out so a turn that
        streams no frames still gets the stamp: the run wires THIS as its
        stream callback when the request did not ask for ``--stream``
        (h-turn1-again: turn ``b00deebf`` ran on the argv fallback lane without
        ``--stream``, so no callback reached the emitter and the record carried
        no ``provider_first_byte`` though the codex stream logged its first
        substantive progress).
        """

        if not delta or self._provider_first_byte_marked:
            return
        self._provider_first_byte_marked = True
        if self._turn_phases is not None:
            self._turn_phases.mark("provider_first_byte")

    def delta(self, delta: str | None) -> None:
        if not delta or self._finished:
            return
        self.first_reply_text(delta)
        segment = self._ensure_segment()
        text = str(delta)
        segment["text"] = str(segment.get("text") or "") + text
        self._emit_chat_frame(
            {
                "type": "segment.delta",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": segment["seq"],
                "id": segment["id"],
                "text": text,
                # Emit time, ms since this turn's emitter started (monotonic):
                # lets a consumer tell which hop bunches streamed text
                # (RT-SEGMENT-DELTA-TMS, launcher MC-STREAM-CHOPPY).
                "t_ms": elapsed_ms(self._started_at),
            }
        )
        if self._spoken is not None:
            with self._spoken_lock:
                if not self._finished:
                    self._speak(self._spoken.feed(text))
        self._notify_update(immediate=False)

    def _speak(self, sentences: list[str]) -> None:
        for text in sentences:
            self._emit_chat_frame({
                "type": "reply.spoken_sentence", "protocol_version": 2,
                "turn_id": self.turn_id, "sentence_index": self._sentence_index, "text": text,
            })
            self._sentence_index += 1

    def end_segment(self, *, state: str = "settled", row_id: object = None) -> None:
        """Close the open segment. ``row_id`` is the id the history read gives the stored row
        these words became (``curation_state.stored_row_id``), when it is stored by now: the tool-call
        row a tool start names, or the reply row at ``finish``
        (RT-FU-A-RUNNING-TURNS-STORED-SAID-THINGS-CARRY-THEIR-ELEMENT-ID). Absent when not stored."""

        segment = self._current_segment
        if segment is None:
            return
        segment["state"] = state
        segment["duration_ms"] = elapsed_ms(segment.get("started_at"))
        segment["settled_at"] = now_iso_micro()
        stored_id = safe_assignment_text(row_id, limit=120) if isinstance(row_id, str) else None
        if stored_id:
            segment["row_id"] = stored_id
        self._emit_chat_frame(
            {
                "type": "segment.end",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": segment["seq"],
                "id": segment["id"],
                "state": state,
                "duration_ms": segment["duration_ms"],
                **({"row_id": stored_id} if stored_id else {}),
            }
        )
        self._current_segment = None
        self._notify_update()

    def _ensure_segment(self) -> dict[str, object]:
        if self._current_segment is not None:
            return self._current_segment
        if self._spoken is not None and self._segment_count:
            with self._spoken_lock:
                if not self._finished:
                    self._speak(self._spoken.next_segment())
        seq = self._next_sequence()
        self._segment_count += 1
        segment = {
            "turn_id": self.turn_id,
            "seq": seq,
            "id": f"{self.turn_id}_seg_{self._segment_count}",
            "kind": "segment",
            "seg_type": "answer" if self._tool_count else "plan",
            "state": "streaming",
            "text": "",
            "started_at": time.monotonic(),
        }
        segment["ttft_ms"] = elapsed_ms(self._started_at)
        self._current_segment = segment
        self.elements.append(segment)
        self._emit_chat_frame(
            {
                "type": "segment.start",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": segment["seq"],
                "id": segment["id"],
                "seg_type": segment["seg_type"],
                "ttft_ms": segment["ttft_ms"],
            }
        )
        # No on_update here: the only caller is delta(), which notifies right
        # after appending its text — flushing before the append would burn the
        # debounce window on an empty segment.
        return segment
