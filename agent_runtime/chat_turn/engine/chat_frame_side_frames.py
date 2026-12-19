"""A chat turn's presentation-only side frames: reasoning summaries, context compaction and provider retry waits."""

from __future__ import annotations

from agent_runtime.vocabulary import safe_assignment_text, safe_text
from agent_runtime.providers import PROVIDER_RETRY_WAIT_FRAME

__layer__ = "stores"
__all__ = ["ChatFrameSideFrames"]


class ChatFrameSideFrames:
    """The side-frame part of ``ChatProtocolV2Emitter``: frames that are not elements and take no element seq."""

    def _reasoning_summary(self, payload: dict[str, object]) -> None:
        """One ``reasoning.summary`` v2 frame, the moment the thinking callback fires.

        Before this the summaries reached the console only through the stored
        trace read at turn end, so every "Thinking" row burst in at once.

        Presentation-only, like ``turn.ack``: not an element, no turn-store
        flush. The durable copy is the trace row
        (``persona_chat_history.trace_rows``, ``reasoning_summary``), bounded at
        the same 500 so the live and the reloaded row say the same thing. It
        takes NO element ``seq`` — that is the element ordering key and a frame
        that is not an element must not punch holes in it. ``after_seq`` is the
        newest element seq issued when the frame was written, so the console
        places it exactly: after that element, before the next.
        """

        text = payload.get("reasoning_summary")
        if text == "_thinking":
            # The thinking channel's placeholder, never content (trace_rows
            # drops it for the same reason).
            return
        text = safe_text(text, limit=500)
        if not text:
            return
        self._reasoning_count += 1
        # The id the progress sink minted and PERSISTED on the stored trace row
        # (`ChatProgressSink._stamp_reasoning_id`) — the launcher pairs the live
        # and the stored Thinking row on it. The emitter's own count is only the
        # fallback for a payload that never crossed the sink.
        index = payload.get("reasoning_index")
        if not isinstance(index, int) or isinstance(index, bool) or index < 1:
            index = self._reasoning_count
        row_id = safe_assignment_text(payload.get("reasoning_id"), limit=200)
        self._emit_chat_frame(
            {
                "type": "reasoning.summary",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "id": row_id or f"{self.turn_id}_reasoning_{index}",
                "reasoning_id": row_id or f"{self.turn_id}_reasoning_{index}",
                "index": index,
                "after_seq": self._seq,
                "text": text,
            }
        )

    def _compaction(self, state: str | None) -> None:
        """One ``context.compaction`` v2 frame per lifecycle edge (``compacting`` once per
        pause, however many heartbeats repeat it; then ``compacted``). Presentation-only,
        like ``reasoning.summary``: no element seq, no segment end. It says the model's
        context was summarised, never that the visible transcript changed."""

        if state is None or state == self._compaction_state:
            return
        self._compaction_state = state
        self._emit_chat_frame(
            {
                "type": "context.compaction",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "state": state,
                "after_seq": self._seq,
            }
        )

    def _provider_retry_wait(self, wait: dict[str, object]) -> None:
        """One ``provider.retry_wait`` v2 frame per retry the turn sits out: the provider's
        refusal (when the waited-on error is one) and when the retry runs, so the console
        stops reading a 600 s wait as "Thinking". Presentation-only, like
        ``context.compaction``: no element seq, no segment end; the next frame of any kind
        (a reply delta, a tool, ``turn.end``) supersedes it."""

        frame: dict[str, object] = {
            "type": PROVIDER_RETRY_WAIT_FRAME,
            "protocol_version": 2,
            "turn_id": self.turn_id,
            "after_seq": self._seq,
            "retry_in_seconds": wait["retry_in_seconds"],
            "attempt": wait["attempt"],
            "max_attempts": wait["max_attempts"],
        }
        if "provider_refusal" in wait:
            frame["provider_refusal"] = wait["provider_refusal"]
        self._emit_chat_frame(frame)
