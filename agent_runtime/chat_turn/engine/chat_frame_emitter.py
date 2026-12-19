"""What a chat turn tells the outside: event-log publishes and the protocol-v2 chat frame emitter.

Separate because it is the turn's only output channel — projection, metadata
and send-refused events, and the ``ChatProtocolV2Emitter`` that writes frames.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Callable, Final, Mapping
import json
import re
import sys
import time
import uuid
from agent_runtime.vocabulary import Event, elapsed_ms, emit_json, now_iso_micro
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token, safe_block, safe_int, safe_text
from agent_runtime.observability import compaction_state
from agent_runtime.store import EventLog
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import safe_handler_anchor
from agent_runtime.chat_turn.engine.mission_chat_turns.records import turn_counts
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import transition_mission_chat_turn
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
from agent_runtime.chat_turn.engine.mission_chat_turns.states import MissionChatTurnPersistOutcome, TURN_STATE_PROJECTED
from agent_runtime.providers import PROVIDER_RETRY_WAIT_FRAME, safe_provider_retry_wait
from agent_runtime.chat_turn.engine.tool_call_outcome import carried_tool_outcome
from agent_runtime.chat_turn.engine.mission_chat_outcome import stamp_retry_answer
from agent_runtime.chat_turn.engine.tool_heartbeat import ToolHeartbeat
from hermes_time import now

__layer__ = "stores"
__all__ = [
    "ChatProtocolV2Emitter",
    "emit_chat_final",
    "mission_chat_emit",
    "publish_persona_chat_metadata_event",
    "publish_persona_chat_projection_event",
    "publish_persona_chat_send_refused_event",
]


def publish_persona_chat_projection_event(
    *,
    session_id: str,
    client_message_id: str,
    turn_id: str,
    persona_id: str,
    persona_instance_id: str,
    active_session_id: str | None,
    native_revision: str | None,
) -> bool:
    """Notify stream consumers after the durable chat projection commits.

    The journal bit makes normal retries exactly-once. Event append deliberately
    precedes the bit: a crash between the two can duplicate a harmless rebuild
    notification, while the opposite order could permanently hide a committed
    reply from a running Launcher stream.
    """

    record = mission_chat_turn_record(
        session_id=session_id,
        client_message_id=client_message_id,
    ) or {}
    if record.get("state") != TURN_STATE_PROJECTED or record.get(
        "projection_event_emitted"
    ):
        return False
    try:
        EventLog().append(
            Event(
                type="persona_chat.projected",
                # Chat is the only lane (contract 45): a chat turn has no task
                # binding to report, so this is a constant rather than an
                # argv-sourced value that could only ever be None.
                task_id=None,
                run_id=None,
                persona_id=persona_id or None,
                ts=now(),
                payload={
                    "persona_instance_id": persona_instance_id,
                    "root_chat_session_id": session_id,
                    "active_session_id": active_session_id or session_id,
                    "client_message_id": client_message_id,
                    "turn_id": turn_id,
                    "native_revision": native_revision,
                    "change_kind": "projection_committed",
                },
                session_id=session_id,
                turn_id=turn_id,
            )
        )
    except Exception:
        # The reply is already durable. Leave the marker false so an
        # idempotent replay repairs the missed notification.
        return False
    outcome = transition_mission_chat_turn(
        session_id=session_id,
        client_message_id=client_message_id,
        turn_id=turn_id,
        state=TURN_STATE_PROJECTED,
        metadata={"projection_event_emitted": True},
        elements=record.get("elements") or [],
    )
    return outcome is MissionChatTurnPersistOutcome.PERSISTED


def publish_persona_chat_metadata_event(
    *,
    session_id: str,
    persona_id: str,
    persona_instance_id: str,
    client_scope: str | None = None,
) -> bool:
    """Notify stream consumers, and the chats list push, that the turn's automatic title moved: the one
    list-move announcement (``chat_list_moves.announce_chat_list_move``), carrying the chat's
    recorded owner."""

    from agent_runtime.chats import announce_chat_list_move

    return announce_chat_list_move(session_id=session_id, persona_instance_id=persona_instance_id,
                                   persona_id=persona_id, change_kind="auto_title_updated",
                                   client_scope=client_scope)


def publish_persona_chat_send_refused_event(
    *,
    session_id: str,
    client_message_id: str | None,
    persona_id: str | None,
    persona_instance_id: str | None,
    error_kind: str,
    lease_owner: dict | None = None,
) -> bool:
    """Record that an operator send was REFUSED before any turn write happened.

    The refusal lanes are the one turn outcome with no durable trace by
    construction: every durable write a mission-chat turn performs lives inside
    ``_mission_chat_commit_turn``, under the chat-root lease, so a send refused
    on the way to that lease writes no operator row, no turn record, and no
    event. The 2026-08-09 investigation went looking for a message the operator
    had definitely sent and found it in exactly zero persistence surfaces —
    history, live log, and turn journal all showed only the turn that was
    holding the lease. A lost operator message was, by design, undiagnosable.

    This is the counter-record. It is deliberately a FACT ABOUT a send, not a
    copy of one:

    * ``client_message_id`` is the idempotency key the operator's client already
      owns, so a refused send can be correlated with the retry that eventually
      landed (or the absence of one) without the text ever leaving the client.
    * the message TEXT is not here and must never be added. Operator text has
      exactly two sanitising chokepoints — the chat persistence path and the
      live-log mirror — and both sit inside the lease this branch never took.
      Writing raw text here would put unsanitised operator prose into
      ``events.jsonl``, which is read by the snapshot/read-model pipeline and
      shipped to every consumer of it. ``error_kind`` plus the identity keys is
      what makes a loss diagnosable; the prose is what makes it a leak.
    * ``lease_owner`` is reduced to pid/kind/acquired_at. The sidecar is
      operator-written JSON read off disk best-effort; only the three scalar
      fields are copied so an oversized or attacker-shaped sidecar cannot ride
      into the payload (events are byte-capped, and a rejected append here would
      lose the very record this exists to keep).

    Returns True when the row landed. Never raises: a refusal that additionally
    failed to record is still a refusal, and the caller's typed envelope must
    reach the client unchanged.

    Registered as ``persona_chat.send_refused``. The first caller was the
    ``chat_busy`` branch — the refusal the incident produced and the only one
    that is genuinely transient. ``_cmd_mission_chat_message``'s three other
    pre-lease guards (``unknown_chat_session``, ``foreign_chat_session``,
    ``retired_persona_instance`` — the explicit-session ownership fences and
    the retired-target pre-flight/mint-race arms) are terminal and
    operator-visible by other means, but a caller cannot tell a terminal
    refusal from a transient one without first correlating it, so they are
    routed through here too: every pre-lease refusal costs one call site and
    leaves the same durable trace.
    """

    owner = lease_owner if isinstance(lease_owner, dict) else {}
    payload = {
        "root_chat_session_id": session_id,
        "client_message_id": safe_assignment_token(client_message_id) or None,
        "error_kind": str(error_kind),
        "persona_instance_id": safe_assignment_token(persona_instance_id) or None,
        "lease_owner_pid": owner.get("pid") if isinstance(owner.get("pid"), int) else None,
        "lease_owner_kind": safe_assignment_token(owner.get("observer_kind")) or None,
        "lease_acquired_at": (
            owner.get("acquired_at") if isinstance(owner.get("acquired_at"), (int, float)) else None
        ),
    }
    try:
        EventLog().append(
            Event(
                type="persona_chat.send_refused",
                # See the projection event above: chat turns carry no task
                # binding under contract 45.
                task_id=None,
                run_id=None,
                persona_id=safe_assignment_token(persona_id) or None,
                ts=now(),
                payload=payload,
                session_id=session_id,
            )
        )
        return True
    except Exception:
        return False


def mission_chat_emit(args, data, plain=None, *, stream=None) -> None:
    """THE one place a mission-chat turn payload leaves this handler.

    Every terminal payload — refusal, replay, blocker, reply — goes out through
    here, so an in-process caller can take the payload DICT instead of scraping
    it back out of stdout.

    Why that matters, and why it is a seam rather than a convention: the
    agent-to-agent relay (``tools/agent_chat_tool.agent_chat_send``) invoked
    this handler in-process under ``contextlib.redirect_stdout`` and then parsed
    the captured text back into JSON. ``redirect_stdout`` rebinds
    ``sys.stdout`` PROCESS-GLOBALLY, so two concurrent relays — which is exactly
    what a detached ``wait: false`` dispatch introduces — would interleave into
    one buffer and, worse, briefly steal the serve process's own stdout
    protocol from every other thread. Handing the caller the dict removes the
    capture entirely.

    ``args.payload_sink`` (absent on every argparse Namespace, so the CLI and
    the serve bridge are untouched) is the seam. When it is present the payload
    is handed over and NOTHING is printed: the caller owns the transport, and a
    nested reply must never land in the OUTER turn's stdout capture. When it is
    absent this prints byte-for-byte what each call site printed before.

    ``plain`` is the non-JSON console line; ``None`` keeps the historical
    ``data["error"]``. ``stream`` overrides the ``args.stream`` read for the one
    site that had already resolved it into a local.
    """

    # A failed turn says what sending again can do, stamped in place (a sink takes the very dict).
    # MUTATION: drop this and test_turn_retry's failed payload reads no retry answer.
    stamp_retry_answer(data)
    sink = getattr(args, "payload_sink", None)
    if callable(sink):
        sink(data)
        return
    # The serve's settle reads the payload itself, not a reprint of it (RT-SETTLE-CLI-SEND-NO-SESSION).
    from agent_runtime.chat_turn.engine.chat_turn_settles import note_turn_payload

    note_turn_payload(data)
    streaming = getattr(args, "stream", False) if stream is None else stream
    if streaming:
        emit_chat_final(data)
    else:
        print(emit_json(data) if args.json else (data["error"] if plain is None else plain))


def emit_chat_final(payload: dict[str, object]) -> None:
    data = dict(payload)
    data["type"] = "chat.final"
    sys.stdout.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _emit_chat_frame(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


# Streamed delta chunks arrive far faster than the turn store can absorb full
# locked rewrites (O(file size) per persist). Delta-driven on_update flushes
# are therefore debounced to at most one per interval; segment boundaries,
# tool events, and the handler-owned write-ahead/terminal persists stay
# immediate and unthrottled.
_CHAT_TURN_INCREMENTAL_FLUSH_INTERVAL_SECONDS = 0.25


class ChatProtocolV2Emitter:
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

    def _tool_started(self, payload: dict[str, object]) -> None:
        seq = self._next_sequence()
        self._tool_count += 1
        name = _tool_name_from_progress(payload)
        command = safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT) or safe_text(
            payload.get("command_label"), limit=_STREAM_TEXT_LIMIT
        )
        tool = {
            "turn_id": self.turn_id,
            "seq": seq,
            "id": f"{self.turn_id}_tool_{self._tool_count}",
            "kind": "tool",
            "name": name,
            "state": "started",
            "args": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
            "command": command,
            "status": safe_text(payload.get("status"), limit=_STREAM_TEXT_LIMIT),
            "summary": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
        }
        # Generic input record (already scrubbed/bounded at the progress sink).
        # Block-preserving: key-per-line structure is the rendering contract.
        tool_input = safe_block(payload.get("tool_input"), limit=1200)
        if tool_input:
            tool["tool_input"] = tool_input
        # The runner's call id (the identity `_match_started_tool` prefers) and
        # the foreground deadline the call runs under; `started_mono` is this
        # process's clock for elapsed/duration and never leaves it.
        call_id = safe_assignment_token(payload.get("tool_call_id"))
        if call_id:
            tool["tool_call_id"] = call_id
        timeout_seconds = safe_int(payload.get("timeout_seconds"))
        if timeout_seconds is not None:
            tool["timeout_seconds"] = timeout_seconds
        tool["started_mono"] = time.monotonic()
        self.elements.append(tool)
        self._active_tools.setdefault(name, []).append(tool)
        self._emit_chat_frame(
            {
                "type": "tool.started",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": tool["seq"],
                "id": tool["id"],
                "name": name,
                "args": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
                "command": command,
                "tool_input": tool.get("tool_input"),
                "tool_call_id": tool.get("tool_call_id"),
                "timeout_seconds": tool.get("timeout_seconds"),
            }
        )
        if self._heartbeat is not None:
            self._heartbeat.ensure_running()

    def _match_started_tool(self, name: str, payload: dict[str, object]) -> dict[str, object] | None:
        """Which STARTED element this finished event belongs to.

        Measured defect (turn-efficiency plan bucket f, Stage 6): two tools of
        the same name started concurrently and this matched by NAME alone, then
        `pop()`ed — LIFO. So finish-A landed on the element started SECOND and
        finish-B on the element started first, and because a finished payload's
        `tool_input` overrides the started one, the elements came out crossed:
        `[0]`'s summary naming one skill while its `tool_input` named the other,
        and `[1]` the reverse. Two `skill_view` calls, two `read_file` calls and
        two more `read_file` calls all landed that way in one live turn record.

        The plan said "key by tool-call id". **There is no tool-call id here**:
        the runner's progress contract is `(event, tool_name, invocation,
        result)` (`agent_runtime/chat_turn/engine/profile_runner/progress.py`
        `_progress_payload_from_callback`) and carries no identifier at all. The
        identity that DOES reach both events is the invocation itself — rendered
        to the `tool_input` block for most tools, and to `command_full` /
        `command_label` for the terminal class, whose `tool_input` is
        deliberately suppressed against the event cap. So the match is on those,
        in that order.

        The fallback when neither side carries an identity is FIFO, not the old
        LIFO: concurrent starts of one tool finish in start order often enough
        that arrival order is the better guess, and it is the guess that was
        measurably wrong before.
        """
        pending = self._active_tools.get(name) or []
        if not pending:
            return None
        call_id = safe_assignment_token(payload.get("tool_call_id"))
        if call_id:
            for index, candidate in enumerate(pending):
                if candidate.get("tool_call_id") == call_id:
                    return pending.pop(index)
        finished_command = safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT) or safe_text(
            payload.get("command_label"), limit=_STREAM_TEXT_LIMIT
        )
        identities = (
            ("tool_input", safe_block(payload.get("tool_input"), limit=1200)),
            ("command", finished_command),
        )
        for field, value in identities:
            if not value:
                continue
            for index, candidate in enumerate(pending):
                if candidate.get(field) == value:
                    return pending.pop(index)
        return pending.pop(0)

    def _tool_finished(self, payload: dict[str, object]) -> None:
        name = _tool_name_from_progress(payload)
        tool = self._match_started_tool(name, payload)
        if tool is None:
            seq = self._next_sequence()
            self._tool_count += 1
            tool = {
                "turn_id": self.turn_id,
                "seq": seq,
                "id": f"{self.turn_id}_tool_{self._tool_count}",
                "kind": "tool",
                "name": name,
            }
            self.elements.append(tool)
        tool["state"] = "finished"
        tool["settled_at"] = now_iso_micro()
        # A settled element must not keep saying "Started tool <name>: …"
        # (RT-TOOL-ROW-SAYS-STARTED): `args` keeps what the call was ABOUT —
        # the started line minus its lead-in — and `summary` takes the
        # finished payload's own line ("Finished tool <name>: passed in <n>ms"),
        # falling back to that same lead-in-free text when the finish has none.
        settled_args = _without_started_lead_in(tool.get("args"))
        if settled_args is not None:
            tool["args"] = settled_args
        finished_summary = safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT)
        settled_summary = finished_summary or _without_started_lead_in(tool.get("summary"))
        if settled_summary is not None:
            tool["summary"] = settled_summary
        tool["status"] = safe_text(payload.get("status"), limit=_STREAM_TEXT_LIMIT) or "ok"
        tool["duration_ms"] = payload.get("duration_ms")
        started = tool.get("started_mono")
        if tool["duration_ms"] is None and isinstance(started, float):
            # The `run.tool.finished` lane carries no duration (upstream's
            # completion callback has none to give); this process timed the call.
            tool["duration_ms"] = int(max(0.0, time.monotonic() - started) * 1000)
        tool.update(carried_tool_outcome(payload))
        files = payload.get("changed_files") or payload.get("files_touched") or []
        if isinstance(files, list):
            tool["files"] = [safe_assignment_text(item, limit=240) for item in files if safe_assignment_text(item, limit=240)]
        # Carry-through started command if the finished payload omits it.
        command = (
            safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT)
            or safe_text(payload.get("command_label"), limit=_STREAM_TEXT_LIMIT)
            or tool.get("command")
        )
        if command:
            tool["command"] = command
        detail = safe_text(payload.get("detail"), limit=_STREAM_TEXT_LIMIT)
        if detail:
            tool["detail"] = detail
        output = safe_text(payload.get("output"), limit=8000)
        if output:
            tool["output"] = output
        exit_code = safe_int(payload.get("exit_code"))
        if exit_code is not None:
            tool["exit_code"] = exit_code
        # T7: the todo tool's structured checklist rides the finished event so the
        # operator console can render it (the store is otherwise in-memory only).
        # Producer-bounded already (profile_runner `_todo_state_payload`); the
        # turn-store re-bounds it in `_safe_elements`.
        # T9d: carry an explicit EMPTY list too (`isinstance(...)`, not
        # `and todo_state`) — a cleared checklist emits `todo_state: []`, which the
        # launcher resolver distinguishes from absence to clear the panel. A
        # non-todo tool never carries the key (the producer returns None for it).
        todo_state = payload.get("todo_state")
        if isinstance(todo_state, list):
            tool["todo_state"] = todo_state
        # Hermes' own count of that checklist, sink-bounded (RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT):
        # the turn store saves it from this element, so the live frame and a reopened chat show one count.
        plan_progress = payload.get("plan_progress")
        if isinstance(plan_progress, dict):
            tool["plan_progress"] = plan_progress
        # Generic input/result record (scrubbed/bounded at the progress sink;
        # block-preserving). Input carries through from the started element when
        # the finished payload omits it, mirroring the command carry-through.
        tool_input = safe_block(payload.get("tool_input"), limit=1200) or tool.get("tool_input")
        if tool_input:
            tool["tool_input"] = tool_input
        # The result half of that record. Only the FINISHED payload carries it,
        # so there is nothing to carry through. Same grade as the turn store's
        # `_tool_fields` (1800 sits above the progress sink's ceiling plus its
        # truncation marker, so this never re-cuts what the sink kept). The
        # frame below always NAMED `tool_result`; nothing set it, so every MCP
        # card read null (events.81417412 line 17588 carries one).
        tool_result = safe_block(payload.get("tool_result"), limit=1800)
        if tool_result:
            tool["tool_result"] = tool_result
        # Patch observability: the local diff artifact's path (same
        # `safe_text` grade `command` rides — paths survive it) plus the
        # +/− counts and the grammar. Scrubbed and bounded at the progress sink;
        # this is the live-turn carrier of the same four fields the snapshot
        # lane carries, so a streaming tile and a reloaded one agree.
        patch_artifact = safe_text(payload.get("patch_artifact"), limit=500)
        if patch_artifact:
            tool["patch_artifact"] = patch_artifact
        for count_key in ("patch_adds", "patch_dels"):
            count = payload.get(count_key)
            if isinstance(count, int) and not isinstance(count, bool):
                tool[count_key] = count
        patch_mode = safe_text(payload.get("patch_mode"), limit=20)
        if patch_mode:
            tool["patch_mode"] = patch_mode
        self._emit_chat_frame(
            {
                "type": "tool.finished",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": tool["seq"],
                "id": tool["id"],
                "name": name,
                "status": tool["status"],
                "outcome": tool.get("outcome"),
                "timed_out": bool(tool.get("timed_out")),
                "tool_call_id": tool.get("tool_call_id"),
                "duration_ms": tool.get("duration_ms"),
                "files": tool.get("files") or [],
                "command": tool.get("command"),
                "detail": tool.get("detail"),
                "output": tool.get("output"),
                "exit_code": tool.get("exit_code"),
                "tool_input": tool.get("tool_input"),
                "tool_result": tool.get("tool_result"),
                **({"todo_state": tool["todo_state"]} if "todo_state" in tool else {}),
                **({"plan_progress": tool["plan_progress"]} if "plan_progress" in tool else {}),
                # Absent-when-absent, like todo_state: a non-patch tool never
                # carries these keys at all, so the launcher's "no affordance"
                # branch is reached by absence rather than by a null sentinel.
                **{
                    key: tool[key]
                    for key in ("patch_artifact", "patch_adds", "patch_dels", "patch_mode")
                    if key in tool
                },
            }
        )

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

#: The mission-chat stream's one-line text bound (``safe_text``'s limit on this lane).
_STREAM_TEXT_LIMIT = 800

#: The started progress line's lead-in (`agent_runtime.chat_turn.engine.profile_runner.tool_payloads._tool_started_payload`:
#: "Started tool <name>" then ": <target>" when there is one).
_STARTED_LEAD_IN = re.compile(r"^\s*Started tool\b[^:]*:?\s*")


def _without_started_lead_in(text: object) -> str | None:
    """``text`` minus a "Started tool <name>: " lead-in; ``None`` when it carried none."""
    if not isinstance(text, str) or not _STARTED_LEAD_IN.match(text):
        return None
    return _STARTED_LEAD_IN.sub("", text, count=1)


def _tool_name_from_progress(payload: dict[str, object]) -> str:
    return safe_assignment_token(payload.get("tool_name") or payload.get("tool")) or "tool"
