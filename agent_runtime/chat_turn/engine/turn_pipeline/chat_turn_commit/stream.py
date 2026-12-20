"""``TurnCommit`` phases ``emitter_created`` and ``write_ahead``: open the turn's protocol-v2 chat stream
(``ChatProtocolV2Emitter``), write the turn ahead, publish its start.

Separate from ``run`` because these phases stand the turn's live channel and durable record up before the
provider call, and carry the steer-readiness the stream reports while it runs.
"""

from __future__ import annotations

import logging

from agent_runtime.chat_turn.engine.operator_images import with_media_lines
from agent_runtime.install_roots import roots
from agent_runtime.chats import verified_turn_account
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY as MISSION_CHAT_TURN_PHASES_KEY
from agent_runtime.chat_turn.engine.mission_chat_phases import mark_from_trace_payload as _mark_turn_phase_from_trace_payload
from agent_runtime.chat_turn.engine.mission_chat_phase_hooks import phase_timing_marker_step
from agent_runtime.chat_turn.engine.mission_chat_steer import start_active_mission_chat_turn
from agent_runtime.chat_turn.engine.chat_turn_redo import TURN_MODEL_FIELDS
from agent_runtime.chat_turn.engine.mission_chat_turns.journal_metadata import STEER_OF_FIELD, safe_steer_of
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import (
    mark_stale_inflight_turns_interrupted,
    persist_mission_chat_turn,
    transition_mission_chat_turn,
)
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    MissionChatTurnPersistOutcome,
    TURN_STATE_PENDING,
)
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.observability import begin_turn_attempts
from agent_runtime.providers import execution_model_route
from agent_runtime.chat_turn.engine.turn_attendance import is_work_requester
from ..chat_turn_instruments import (
    _registry_probe_rounds,
    _visibility_bundle_builds,
)
from agent_runtime.chat_turn.engine.chat_frame_emitter import ChatProtocolV2Emitter
from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text
from ..chat_history_writes import (
    _mirror_persona_chat_message,
    close_cut_off_transcript,
    stored_step_row_id,
)


__layer__ = "lanes"
__all__ = ["_StreamPhases", "interrupt_dead_turns"]

logger = logging.getLogger(__name__)


def interrupt_dead_turns(session_db, session_id: str, client_message_id: str) -> list[str]:
    """A turn's start, under its root's lease: every OTHER in-flight record is a dead turn's.

    Each is flipped ``interrupted`` and, when any was, the cut-off transcript is closed before this turn's
    own message lands (``chat_history_writes.close_cut_off_transcript``, through the turn's own ``session_db``), so that message reaches the model as a turn of
    its own. This is the write a boot sweep used to make; it now waits for the chat's next turn
    (RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP), and until then the
    history reads the dead record as interrupted. Returns the flipped client message ids.
    """

    flipped = mark_stale_inflight_turns_interrupted(
        session_id=session_id,
        active_client_message_id=client_message_id,
    )
    if flipped:
        # MUTATION: drop this call and test_queued_message_after_restart_is_its_own_turn reddens.
        close_cut_off_transcript(session_db, session_id)
    return flipped


def _steer_hot_window(window, payload) -> None:
    """h-chatperf: each provider wait is a latency-critical window.

    Opened at the dispatch marker (``request_assembled``) and closed when the
    provider call returns (``provider_returned``, every provider path), so a core
    build stands aside for the upload, the provider's wait AND the stream -- not
    only until the response headers, which an SSE endpoint sends long before its
    first token (``agent_runtime.snapshot_turn_yield``).
    Read from the same closed marker set the phase marks are, never from text.
    """

    if window is None or not isinstance(payload, dict) or payload.get("phase") != "timing":
        return
    step = payload.get("step")
    from agent_runtime.observability import CONVERSATION_PROVIDER_RETURNED_STEP, CONVERSATION_REQUEST_ASSEMBLED_STEP

    if step == CONVERSATION_REQUEST_ASSEMBLED_STEP:
        window.open()
    elif step == CONVERSATION_PROVIDER_RETURNED_STEP:
        window.close()


def _is_work_turn(requested_by) -> bool:
    """A Work run's turn (``requested_by`` ``work:<request>``, ``work_store/persona_turn.py``).

    RULED 2026-11-12 (RT-STEER-ONLY-STREAMING-TURNS): a Work turn takes an operator steer though it
    streams to no screen — the operator watches it on the board; a forged delivery or relay turn does not.
    """

    return is_work_requester(requested_by)


class _StreamPhases:
    """The ``TurnCommit`` methods that open the turn's stream and write it ahead of the provider call."""

    def _open_stream(self) -> None:
        """The protocol-v2 emitter and the turn's trace buffer. Marks ``emitter_created``."""

        session_id = self.session_id
        client_message_id = self.client_message_id
        self.stream = bool(getattr(self.args, "stream", False))
        self.stream_emitter = ChatProtocolV2Emitter(
            turn_id=safe_assignment_token(client_message_id),
            client_message_id=client_message_id,
            emit_frames=self.stream,
            defer_start=True,
            prepare_spoken_reply=getattr(self.args, "prepare_spoken_reply", False),
            on_update=lambda emitter: persist_mission_chat_turn(
                session_id=session_id,
                client_message_id=client_message_id,
                turn_id=emitter.turn_id,
                elements=emitter.elements,
            ),
            # The emitter owns exactly ONE phase mark: the first token off the
            # provider. It is taken there because `delta()` is the first site in
            # this process that has seen a provider byte, and taking it there costs
            # no provider-client surgery. Guarded by a boolean read so the cost is
            # per TURN, not per token.
            turn_phases=self.turn_phases,
        )
        self.turn_phases.mark("emitter_created")
        self.trace_payloads: list[dict[str, object]] = []

    def _stream_progress(self, payload: dict[str, object] | None) -> None:
        if payload:
            self.trace_payloads.append(payload)
            from agent_runtime.observability import TRANSPORT_REQUEST_SENT_STEP

            if phase_timing_marker_step(payload) == TRANSPORT_REQUEST_SENT_STEP:
                self.provider_request_dispatched = True
            # The conversation loop's dispatch-start marker becomes the
            # `request_assembled` phase mark here — the loop cannot hold the
            # turn's TurnPhaseMarks itself (it lives a layer below the
            # harness), so the mark rides the trace payload it already emits.
            # Same-process, synchronous callback chain: the receipt instant IS
            # the emission instant to within the callback's own cost.
            _mark_turn_phase_from_trace_payload(self.turn_phases, payload)
            _steer_hot_window(getattr(self, "hot_window", None), payload)
            if payload.get("type") == "run.tool.started" and payload.get("tool_call_id"):
                # The words said before this tool are already stored as its tool-call row: the
                # segment that ends here names that row (RT-FU-A-RUNNING-TURNS-STORED-SAID-THINGS-CARRY-THEIR-ELEMENT-ID).
                # MUTATION: drop this stamp and test_a_said_thing_before_a_tool_names_its_stored_row reds.
                payload = {**payload, "said_row_id": stored_step_row_id(
                    self.session_db, getattr(self, "active_session_id", None) or self.session_id,
                    str(payload["tool_call_id"]))}
        self.stream_emitter.progress(payload)

    def _agent_ready_for_steer(self, agent):
        # ── the two marks that bracket profile bootstrap ───────────────────
        # The runner calls this the instant the agent object exists and
        # IMMEDIATELY starts the conversation when it returns, so `agent_ready`
        # is the end of profile bootstrap (tool-registry probe rounds, plugin
        # discovery, auxiliary-client probes — the ~5.4 s that gap G1 said
        # nothing on the record could see) and `provider_request_started` is
        # the handoff to the model turn.
        #
        # Stated exactly, because the name is generous: prompt assembly inside
        # ``run_conversation`` happens AFTER this mark, so it lands inside the
        # span this mark opens. `request_assembled` (marked from the loop's
        # dispatch-start trace payload in `_stream_progress`) closes that
        # honestly WITHOUT provider-client surgery: request_started →
        # request_assembled is hermes assembly, request_assembled →
        # provider_first_byte is client init + network + provider. Both marks
        # here are ABSENT when the runner never reached agent construction — a
        # cold-init failure reports no agent_ready, which is the truth about
        # it.
        turn_phases = self.turn_phases
        turn_phases.mark("agent_ready")
        # Per-attempt transport evidence (RT-PROVIDER-REQUEST-START): the settle reads
        # "nothing left" only off it, never off an absent `request_sent`.
        self.transport_attempts = begin_turn_attempts(
            agent, route_of=execution_model_route, publish_route=self.presence.publish_model_route)
        turn_phases.count_delta("registry_probe_rounds", _registry_probe_rounds())
        turn_phases.count_delta("visibility_bundle_builds", _visibility_bundle_builds())
        try:
            if not getattr(self.args, "stream", False) and not _is_work_turn(self.turn_record.requested_by):
                return None
            from agent_runtime.chat_turn.engine import chat_root_send_queue

            handle = start_active_mission_chat_turn(
                runtime_root=roots.store_root(),
                session_id=self.session_id,
                agent=agent,
                persona_id=self.normalized_persona,
                persona_instance_id=self.instance.id,
                client_message_id=self.client_message_id,
                input_position=self.stream_emitter.input_position,
                # Kept beside the watcher's ledger: a steer this turn accepts and then dies
                # with is queued by the next serve boot from these, not after the operator's
                # next send (RT-DEAD-TURN-STEER-WAITS-FOR-NEXT-TURN).
                send_args=chat_root_send_queue.persistable_args(self.args, origin=self.turn_record.origin),
            )
            return handle.close
        finally:
            self.provider_request_started = True
            turn_phases.mark("provider_request_started")

    def _operator_origin(self, account):
        from agent_runtime.agents import install_id
        from agent_runtime.chat_turn.engine.mission_chat_turns.records import operator_origin

        if not account or not account[0] or getattr(self.args, "client_scope", None) != account[0]:
            return None
        return operator_origin(install_id(), account[0], self.session_id,
                               self.stream_emitter.turn_id, self.client_message_id)

    def _write_ahead(self) -> None:
        """The turn's first durable record, its START, and the live-log mirror. Marks ``write_ahead``."""

        session_id = self.session_id
        client_message_id = self.client_message_id
        stream_emitter = self.stream_emitter
        interrupt_dead_turns(self.session_db, session_id, client_message_id)
        # Marked BEFORE the write it names, on purpose: the write-ahead record
        # is the first durable trace of this turn, and it has to be able to
        # describe its own admission. Every phase mark that names a PERSIST is
        # taken at the moment the persist is issued, so the block a record
        # carries is always complete as of that record.
        self.turn_phases.mark("write_ahead")
        self.turn_account = verified_turn_account(self.session_db, session_id, self.args)
        self.origin = self._operator_origin(self.turn_account)
        self.write_ahead_outcome = transition_mission_chat_turn(
            origin=self.origin,
            session_id=session_id,
            client_message_id=client_message_id,
            turn_id=stream_emitter.turn_id,
            state=TURN_STATE_PENDING,
            elements=stream_emitter.elements,
            # The turn's start is its admission (``turn_record``), not this write's own clock.
            started_at=self.turn_record.started_at,
            metadata={
                "root_chat_session_id": session_id,
                "active_session_id": self.active_session_id,
                "persona_instance_id": self.instance.id,
                "pending_user_message": self.message,
                # The pasted images' stored files: a retry or replay of this record names the same bytes.
                **({"pending_user_images": list(self.user_image_paths)} if getattr(self, "user_image_paths", ()) else {}),
                **({"pending_user_files": [str(f.path) for f in self.user_files]} if getattr(self, "user_files", ()) else {}),
                # No ``provider_submitted``: its one writer is the provider boundary (``turn_may_have_run``).
                # Rides the persist that already happens — no new write. On a
                # turn that dies before the provider this is the ONLY phase
                # block that ever lands, and its provider_* keys are absent.
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
                # D2.04: stored once, here; every later persist merges it forward.
                **({"retry_of": self.retry_of} if self.retry_of else {}),
                # RT-CHAT-TURN-MODEL-AND-REDO: the model this turn alone ran on, echoed on its reply row.
                **{key: value for key in TURN_MODEL_FIELDS if (value := getattr(self.args, key, None))},
                # RT-CHAT-TURN-INPUT-MODE: a spoken turn stays spoken across a restart.
                **({"input_mode": self.args.input_mode} if getattr(self.args, "input_mode", None) else {}),
                # A late steer's own turn: the operator steers it delivers, as its queued send named them.
                **({STEER_OF_FIELD: named} if (named := safe_steer_of(getattr(self.args, STEER_OF_FIELD, None))) else {}),
            },
        )
        # C1h-bis: the turn's START, published the moment its row is real and
        # not one line earlier. The hub builds a FRESH projection when the event
        # log moves, so an event appended before this record exists produces a
        # frame with no row on it — indistinguishable, to a second console, from
        # never publishing at all. Gated on the record actually persisting for
        # the same reason: a skipped or rejected journal write leaves nothing for
        # the projection to carry, and announcing it would be a claim about a row
        # that is not there. (Such a turn never runs: the provider boundary's
        # ``executing`` transition has no ``pending`` record to advance and
        # fails it.) An append that FAILS is retried at the provider boundary.
        if self.write_ahead_outcome is MissionChatTurnPersistOutcome.PERSISTED:
            stream_emitter.start(self.origin)
            self._publish_start()
        else:
            self.origin = None
            stream_emitter.start()
        # h-chatperf: the pre-admit window closes once the start row is REAL and
        # published, so the core build that stood aside for it starts now and
        # carries the row in one build instead of being followed by a second.
        # Captured on THIS thread (the handler's): the provider-wait windows are
        # steered from the progress callback, which may run elsewhere.
        # RT-WORKTREE-RECORDED-ON-SLOT: observe the workspace's bound repo slots now and at the
        # turn's end, so a worktree this turn cuts is recorded against its slot (off this thread).
        from agent_runtime.workspaces import start_turn_observation

        self.worktree_watch = start_turn_observation(
            getattr(self.instance, "workspace_id", None), persona_instance_id=self.instance.id,
            chat_id=session_id, turn_id=stream_emitter.turn_id)
        from agent_runtime.chat_turn.engine.turn_activity import current_hot_window

        self.hot_window = current_hot_window()
        if self.hot_window is not None:
            self.hot_window.close()
        # Live-log mirror, at the write-ahead point ON PURPOSE: this lane does
        # not append the operator row itself (native continuity: the runtime
        # persists it with the turn), and a head agent checking on a teammate
        # MID-TASK needs to see the order it was given before the turn ends —
        # not only once the reply lands. Redacted through the same write
        # boundary the persisted row crosses; deduped on
        # (role, client_message_id) so a resend of this turn cannot double it.
        # The relay marker rides along so a teammate's relayed message is
        # attributed to the SENDER in the grep file instead of reading as the
        # operator — the same attribution the conversation projection carries.
        _mirror_persona_chat_message(
            session_db=self.session_db,
            session_id=session_id,
            role="user",
            text=redact_persona_chat_text(
                with_media_lines(self.chat_message, getattr(self, "user_image_paths", ()))
            ),
            client_message_id=client_message_id,
            turn_id=stream_emitter.turn_id,
            relay_marker=self.relay_sender_marker,
        )

    def _publish_start(self) -> None:
        """Announce the turn's start; idempotent (``ChatTurnPresence`` publishes once)."""

        self.presence.publish_started(
            session_id=self.session_id,
            client_message_id=self.client_message_id,
            turn_id=self.stream_emitter.turn_id,
            persona_id=self.normalized_persona,
            persona_instance_id=self.instance.id,
            active_session_id=self.active_session_id,
        )
