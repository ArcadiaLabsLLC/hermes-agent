"""``TurnCommit`` phases from ``context_built`` to ``stream_done``: build, observe, stream, run the model.

Separate because this is the half of the turn that crosses the provider
boundary. Everything before it can still answer from the journal; everything
after it settles what the provider returned (``settle``).
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from agent_runtime.chat_turn.engine.operator_files import with_file_lines
from agent_runtime.chat_turn.engine.operator_images import with_media_lines
from agent_runtime.running_work import relay_policy
from agent_runtime.install_roots import paths
from agent_runtime.chats import is_auxiliary_chat, verified_turn_account
from agent_runtime.vocabulary import emit_json
from agent_runtime.store import resolve_mission_chat_turn_seconds
from agent_runtime.observability import ContextBuildLaps
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY as MISSION_CHAT_TURN_PHASES_KEY
from agent_runtime.chat_turn.engine.mission_chat_phases import mark_from_trace_payload as _mark_turn_phase_from_trace_payload
from agent_runtime.chat_turn.engine.mission_chat_phase_hooks import on_request_sent, phase_timing_marker_step
from agent_runtime.chat_turn.engine.mission_chat_steer import start_active_mission_chat_turn
from agent_runtime.chat_turn.engine.mission_chat_workdir import RUN_WORKDIR_ARG
from agent_runtime.chat_turn.engine.chat_turn_redo import TURN_MODEL_FIELDS, redone_message_ids
from agent_runtime.chat_turn.engine.mission_chat_turns.records import STEER_OF_FIELD, safe_steer_of
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import (
    mark_stale_inflight_turns_interrupted,
    persist_mission_chat_turn,
    transition_mission_chat_turn,
)
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import is_turn_message, mission_chat_turn_records
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    MissionChatTurnPersistOutcome,
    TURN_STATE_EXECUTING,
    TURN_STATE_PENDING,
)
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats import persona_chat_runtime_registry, safe_native_history
from agent_runtime.agents import GPTPersonaRuntime
from agent_runtime.skills import TurnRootRegistries, revalidate_served_roots
from agent_runtime.chat_turn.record.tool_turn_history import persist_tool_turn_actual
from agent_runtime.vocabulary import list_flag_or_empty
from agent_runtime.observability import begin_turn_attempts
from agent_runtime.providers import execution_model_route
from agent_runtime.chat_turn.engine.turn_attendance import attended_for_requester, is_work_requester
from ..chat_admission import (
    _prewarm_constructions_overlapped,
    _registry_probe_rounds,
    _safe_pre_admit_timings,
    _turn_skill_resolver,
    _visibility_bundle_builds,
    _visibility_bundle_rebuild_components,
)
from agent_runtime.chat_turn.engine.chat_frame_emitter import ChatProtocolV2Emitter
from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text
from ..chat_history_writes import (
    _mirror_persona_chat_message,
    _persona_chat_fault_injection,
    _resolve_relay_sender_marker,
    stored_step_row_id,
)
from agent_runtime.chats import (
    persona_chat_native_history,
    persona_chat_native_revision_of_read,
    persona_chat_native_tip,
    chat_session_model_config,
)

__layer__ = "lanes"
__all__ = ["_RunPhases"]

logger = logging.getLogger(__name__)

#: The roots a turn's ``TurnRootRegistries`` served from the process cache are re-walked once its request
#: has left: the turn that makes the map registers the skills feature's re-walk on ``request_sent``.
on_request_sent(revalidate_served_roots)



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

def _resident_native_history(runtime_registry, session_db, root_session_id: str):
    """``(tip, history)`` from the resident actor when the lineage stamp still matches, else ``None``."""

    if runtime_registry is None:
        return None
    from agent_runtime.chats import lineage_stamp

    try:
        stamp = lineage_stamp(session_db, root_session_id)
    except Exception:  # health: allow BLE001 -- a stamp is an optimisation; the read stays the authority
        logger.debug("lineage stamp unavailable for %s", root_session_id, exc_info=True)
        return None
    return runtime_registry.resident_native_history(root_session_id, stamp=stamp)



def _is_work_turn(requested_by) -> bool:
    """A Work run's turn (``requested_by`` ``work:<request>``, ``work_store/persona_turn.py``).

    RULED 2026-11-12 (RT-STEER-ONLY-STREAMING-TURNS): a Work turn takes an operator steer though it
    streams to no screen — the operator watches it on the board; a forged delivery or relay turn does not.
    """

    return is_work_requester(requested_by)

def turn_resolvers_of(commit) -> Any:
    """The turn's :class:`MissionChatTurnResolvers`, composed once per turn from the door's bound composer.

    The context build composes them first; a phase that runs before it (or a settle after a refusal)
    composes them here. Unbound, ``bound_turn_resolvers`` raises: the turn fails loudly.
    """

    resolvers = getattr(commit, "turn_resolvers", None)
    if resolvers is None:
        from agent_runtime.chat_turn.engine.mission_chat_door import bound_turn_resolvers

        resolvers = commit.turn_resolvers = bound_turn_resolvers()
    return resolvers


class _RunPhases:
    """The ``TurnCommit`` methods that build the turn and run it through the provider."""

    def _build_context(self) -> None:
        """Native history, the relay marker and the WHOLE per-turn context. Marks ``context_built``."""

        # Function-local: the builder's module is not on the harness import path.
        from agent_runtime.chat_turn.engine.mission_chat_turn_context import build_mission_chat_turn_context

        args = self.args
        session_db = self.session_db
        session_id = self.session_id
        # SessionDB's native structured lineage is the sole continuation authority.
        # The Mission Control projection is never folded into this input.
        # h-chatperf: the native-history reload, timed. Every turn re-reads the
        # lineage from SessionDB (the sole continuation authority), and until
        # this span it hid inside ``context_built`` beside the skill preload.
        _history_started = time.monotonic()
        # r-turn: the span's remaining parts, as exclusive laps on a log receipt (never a durable key).
        laps = ContextBuildLaps()
        runtime_registry = persona_chat_runtime_registry()
        laps.lap("registry")
        # lineage-stamp S3: a resident actor whose stamped history is still current
        # hands that history over; any write to the lineage since moves the stamp.
        reused = _resident_native_history(runtime_registry, session_db, session_id)
        self.turn_phases.label("context_native_history_source", "read" if reused is None else "resident")
        if reused is not None:
            active_session_id, native_history = reused
        else:
            active_session_id = persona_chat_native_tip(session_db, session_id)
            native_history = persona_chat_native_history(session_db, active_session_id)
        laps.lap("history_read")
        history_read = native_history
        redone_ids = frozenset(redone_message_ids(
            mission_chat_turn_records(session_id=session_id), current=str(self.client_message_id or ""),
            current_redo_of=self.redo_of))
        kept_history = [
            item for item in (native_history or [])
            if not is_turn_message(
                str(item.get("platform_message_id") or item.get("message_id") or ""), redone_ids,
            )
        ]
        native_history = safe_native_history(kept_history)
        laps.lap("redone_filter")
        self.active_session_id = active_session_id
        self.native_history = native_history
        self.pre_admit_timings.update(
            _safe_pre_admit_timings(
                {"context_native_history_ms": max(0, int((time.monotonic() - _history_started) * 1000))}
            )
        )
        # w1-sendprep: the revision of the lineage just read, not of a second full read;
        # when the journal filter dropped nothing, the fed history IS its safe form.
        self.native_revision_before = persona_chat_native_revision_of_read(
            session_db, session_id, active_session_id, history_read,
            safe_history=native_history if len(kept_history) == len(history_read or []) else None,
        )
        laps.lap("revision")
        self.runtime_registry = runtime_registry
        # RT-MISSION-CHAT-MESSAGE-TAKES: the request text names each staged file by a
        # ``FILE:<path>`` line (owner RULED 2026-10-19: staged, never inlined). The mirrored
        # row below composes from this same text, so the two cannot differ.
        self.chat_message = with_file_lines(self.message, getattr(self, "user_files", ()))
        # Relay sender attribution: resolve who sent this incoming message ONCE
        # (agent_chat_send relays carry requested_by="agent:<caller session>") and
        # hand the typed marker to the runtime, which stamps it on the native user
        # row it persists for this turn. Without it the target's transcript renders
        # a relayed message as the OPERATOR. Operator/CLI sends resolve to None →
        # no marker → byte-identical persistence.
        #
        # This lane stopped appending the incoming row itself when native session
        # continuity landed (c60413e17); the marker therefore rides
        # `mission_chat_reply(relay_sender_marker=)` down to the single seam that
        # types the row the RUNTIME writes (profile_runner.
        # stage_persona_chat_user_row_marker) rather than a second write here.
        relay_sender_marker = _resolve_relay_sender_marker(
            self.turn_record.requested_by,
            instance_store=self.instance_store,
            relay_chain_in=self.relay_chain_in,
        )
        self.relay_sender_marker = relay_sender_marker
        laps.lap("relay_marker")

        # The WHOLE per-turn context — wall budget, capability account, situational
        # HUD + delivery, skill preload envelope, workspace AGENTS.md, runtime
        # signature, volatile tail — is assembled by one unit-testable builder
        # (`agent_runtime.chat_turn.engine.mission_chat_turn_context`). Assembled there, it is
        # guarded by tests that assert the composed bytes. What remains here is
        # composition: gather the turn's inputs, call the builder, send.
        #
        # G10: an explicit --max-seconds ALWAYS wins. Its absence means NO wall clock
        # on a turn a person sent and is watching (RT-CHAT-TURN-FOUR-MINUTE-CLOCK,
        # owner 2026-11-12), and the operator's configured lane default
        # (agent_runtime.mission_chat.default_max_seconds, itself 240s when unset)
        # on an unattended one. A QA checkpoint override needs a clock to open
        # against, so a turn carrying one keeps the lane default.
        # chat-turn-prep CP-5, Stage 8: ONE registry snapshot per physical root for
        # the whole turn. The preload policy walks the roots first and fills this
        # map; the prompt-observability resolver below is constructed around the
        # same object, so its ``resolve()`` and its per-name
        # ``_resolved_skill_receipt`` calls read what the preload already took
        # instead of re-walking.
        #
        # Keyed by RESOLVED ROOT PATH, which is what makes the hand-off safe: the
        # observability row runs inside ``persona_profile_context`` and this builder
        # does not, so the two lanes can legitimately enumerate different root
        # LISTS. A per-path key needs no agreement about the list — a root both
        # lanes see is walked once, a root only one lane sees is walked by that
        # lane, and a registry is a pure function of its root's contents either way.
        #
        # Turn-local by construction: born here, dies with this object, never
        # attached to the context, the row, a persisted record or a wire frame.
        # h-warm-phases: a root this map has not seen is read from the process registry cache when
        # it holds one, and re-walked off-thread after this turn's ``request_sent``.
        self.turn_root_registries: dict[str, Any] = TurnRootRegistries()
        session_model_config = chat_session_model_config(session_db, session_id)
        laps.lap("model_config")

        self.turn_context = build_mission_chat_turn_context(
            persona=self.persona,
            instance=self.instance,
            config=self.cfg,
            session_id=session_id,
            native_history=native_history,
            model_selection=self.model_selection,
            session_model_config=session_model_config,
            max_seconds=resolve_mission_chat_turn_seconds(
                getattr(args, "max_seconds", None),
                attended=attended_for_requester(self.turn_record.requested_by)
                and getattr(getattr(self, "qa_turn_overrides", None), "checkpoint_after_seconds", None) is None,
            ),
            relay_deadline_epoch=self.relay_deadline,
            relay_chain=self.turn_relay_chain,
            min_relay_seconds=relay_policy.MIN_RELAY_BUDGET_SECONDS,
            agents_file=getattr(args, "agents_file", None),
            surface_prompt=getattr(args, "surface_prompt", "") or "",
            # The builder iterates the selection and an empty one selects nothing,
            # so it cannot tell an absent ``--skill`` from an empty one.
            requested_skills=list_flag_or_empty(args, "skills"),
            root_registries=self.turn_root_registries,
            run_workdir=getattr(args, RUN_WORKDIR_ARG, None),
            resolvers=turn_resolvers_of(self),
        )
        laps.lap("builder")
        laps.emit(getattr(self, "client_message_id", None), source="read" if reused is None else "resident")
        self.turn_phases.mark("context_built")

    def _observe(self) -> None:
        """The record-at-injection observability row and the fed envelope. Marks ``observability_built``."""

        turn_context = self.turn_context
        instance = self.instance
        # Stage 6 item 2: taken off the built context, not re-measured. The builder
        # timed its own three sub-spans (`mission_chat_turn_context`.
        # ``CONTEXT_TIMING_KEYS``) because only it can see them; this is the fold.
        self.pre_admit_timings.update(_safe_pre_admit_timings(getattr(turn_context, "timings", None)))
        # The same object the runner's checkpoint clamp is armed from below, so the
        # number the agent was told and the number the runtime enforces cannot drift.
        wall_budget = turn_context.wall_budget
        self.wall_budget = wall_budget
        # Record-at-injection: the observability row carries the very HUD dict that
        # was rendered into the fed block, so the operator's CONTEXT peek shows
        # exactly what the agent was told — never a later re-derivation.
        # h-chatperf: every resolve under the row -- including the per-name
        # receipts that reach ``resolve_skill`` without a map -- shares the
        # turn's registries instead of re-walking the roots.
        from agent_runtime.skills import skill_root_registry_scope

        with skill_root_registry_scope(self.turn_root_registries):
            prompt_context = self._prompt_observability_row(turn_context, instance)
        self.turn_phases.mark("observability_built")
        # Stage 6 item 2, the row's half — POPPED, not read: the mapping exists to
        # reach this fold and nothing downstream may see it. The row travels on to
        # the terminal frame's echo and to the persist chokepoint, and neither is a
        # place for a second copy of a number the ledger already carries.
        self.pre_admit_timings.update(
            _safe_pre_admit_timings(
                prompt_context.pop(turn_resolvers_of(self).prompt_observability_timings_key, None)
                if isinstance(prompt_context, dict)
                else None
            )
        )
        # The envelope is rendered last because it needs the observability row's
        # context_id; body and volatile tail both come from the one built context.
        self.situational_hud_content = turn_context.runtime_context_envelope(
            context_id=str(prompt_context["context_id"])
        )
        self.prompt_context = prompt_context
        manifest_hash = safe_assignment_token(prompt_context.get("skill_manifest_hash"))
        instance.skill_manifest_hash = manifest_hash
        if not is_auxiliary_chat(instance.id, self.session_id):
            # Field-scoped on a fresh read, like the settle's return-to-idle.
            self.instance = self.instance_store.patch_fields(
                instance.id, skill_manifest_hash=manifest_hash
            )

    def _prompt_observability_row(self, turn_context, instance):
        """The record-at-injection row (``_observe``'s build, lifted so the
        registry scope can wrap it).

        The row's workspace is the one the turn RESOLVED
        (``turn_context.lane_workspace``: the lane's own pointer, else the active
        workspace) — the same resolution the Runtime Situation scope line is
        named from. The resolved workspace is the context authority.
        """

        args = self.args
        workspace = turn_context.lane_workspace
        return turn_resolvers_of(self).mission_chat_prompt_observability(
            persona=self.persona,
            persona_instance_id=instance.id,
            session_id=self.session_id,
            # task_id/goal_id intentionally not passed: both are defaulted kwargs and
            # the retired mission lane was their only source on this path.
            turn_id=safe_assignment_token(self.client_message_id),
            surface_prompt=getattr(args, "surface_prompt", "") or "",
            limiting_wrapper_active=False,
            session_db=self.session_db,
            current_message=self.message,
            model_selection=self.model_selection,
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            workspace_agents=turn_context.workspace_agents,
            workspace_receipt=turn_context.workspace_agents_receipt,
            situational_hud=turn_context.situational_hud,
            situational_hud_revision=turn_context.situational_hud_revision,
            situational_hud_delivery=turn_context.situational_hud_delivery,
            queued_skills=list(turn_context.skills.queued),
            required_preload_skills=list(turn_context.skills.required),
            preloaded_skills_loaded=list(turn_context.skills.loaded),
            preloaded_skills_missing=list(turn_context.skills.missing),
            instance_skill_overrides=(
                list(instance.skill_overrides)
                if instance.skill_overrides is not None
                else None
            ),
            skill_resolver=_turn_skill_resolver(
                self.turn_root_registries, turn_resolvers_of(self).skill_observability_resolver
            ),
        )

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
                runtime_root=paths.store_root(),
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
        mark_stale_inflight_turns_interrupted(
            session_id=session_id,
            active_client_message_id=client_message_id,
        )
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

    def _cross_provider_boundary(self) -> None:
        """Journal ``executing`` with the request fingerprint; only then is the provider submitted."""

        stream_emitter = self.stream_emitter
        request_fingerprint = hashlib.sha256(
            emit_json(
                {
                    "root": self.session_id,
                    "client": self.client_message_id,
                    "turn": stream_emitter.turn_id,
                    "model": self.model_selection.get("effective_model"),
                    "message": self.message,
                }
            ).encode("utf-8")
        ).hexdigest()
        executing_outcome = transition_mission_chat_turn(
            session_id=self.session_id,
            client_message_id=self.client_message_id,
            turn_id=stream_emitter.turn_id,
            state=TURN_STATE_EXECUTING,
            metadata={
                "provider_submitted": True,
                "provider_request_fingerprint": request_fingerprint,
            },
            elements=stream_emitter.elements,
        )
        if executing_outcome is not MissionChatTurnPersistOutcome.PERSISTED:
            raise RuntimeError(
                f"provider boundary journal transition failed: {executing_outcome.value}"
            )
        # RT-RUNNING-TURN-START-NEVER-PUBLISHED-ONCE-UNDER-LOAD: a start whose
        # append failed at the write-ahead (the EventLog lock is bounded too)
        # is retried here, before the model runs, so the turn — and its END,
        # which pairs with a landed START — is never silent on the stream lane.
        # A no-op once the start landed.
        self._publish_start()
        self.provider_submitted = True
        _persona_chat_fault_injection("after_provider_boundary")

    def _run_model(self) -> None:
        """The model turn itself, under the relay chain's shared deadline. Marks ``stream_done``."""
        # Prepared manifest snapshots must never serve later tool authorization.
        preparation_epoch = getattr(getattr(self, "turn_root_registries", None), "preparation_epoch", None)
        if preparation_epoch is not None:
            preparation_epoch.close()

        args = self.args
        turn_context = self.turn_context
        model_selection = self.model_selection
        stream_emitter = self.stream_emitter
        # Chained relays share one deadline: this hop's wall budget is capped
        # by the time left on the chain, and the deadline is seeded (root
        # turns mint it) so deeper hops inherit the same clock. Both facts come
        # from the ONE `wall_budget` object resolved above — the same object the
        # agent's HUD line was rendered from, so the number the model was told
        # and the number the runner enforces can never drift apart.
        # Relative window handed to the runner: time from NOW to the same
        # absolute deadline the agent's HUD line quoted, so prompt assembly
        # cannot let the enforced wall outlive the shared chain deadline.
        # A turn with no wall clock (``wall_budget is None``: attended, no stated
        # budget) hands the runner no wall and seeds no chain deadline — a hop it
        # relays mints its own, exactly as a hop from outside any chain does.
        relay_wall_seconds = None if self.wall_budget is None else max(
            relay_policy.MIN_RELAY_BUDGET_SECONDS,
            self.wall_budget.remaining_seconds(),
        )
        _relay_chain_token = relay_policy.RELAY_CHAIN.set(self.turn_relay_chain)
        _relay_deadline_token = relay_policy.RELAY_DEADLINE.set(
            None if self.wall_budget is None else self.wall_budget.deadline_epoch
        )
        # The turn's own id rides beside the chain so a dispatch this turn makes
        # is owned by it (``dispatch_store`` ``parent_turn_id``) and Stop on this
        # turn can reach that work.
        _relay_parent_token = relay_policy.RELAY_PARENT_TURN.set(
            str(self.client_message_id or "")
        )
        # situational_hud / situational_hud_content were resolved once above
        # (record-at-injection): the write-ahead row, the fed block here, and
        # the post-turn row all carry the same object.
        try:
            self._cross_provider_boundary()
            self.chat_result = GPTPersonaRuntime(
                default_provider=self.cfg.default_provider,
                default_model=self.cfg.default_model,
                session_db=self.session_db,
                persist_agent_session=True,
            ).mission_chat_reply(
                # The chat-session override wins over the instance tier (including api_mode).
                self.persona,
                self.chat_message,
                session_id=self.active_session_id,
                permission_session_id=self.session_id,
                persona_instance_id=self.instance.id,
                conversation_history=self.native_history,
                reuse_current_user_message=(
                    self.journal_state == TURN_STATE_PENDING and bool(self.replay.get("operator"))
                ),
                user_image_paths=getattr(self, "user_image_paths", ()),
                relay_sender_marker=self.relay_sender_marker,
                attended=attended_for_requester(self.turn_record.requested_by),
                root_chat_session_id=self.session_id,
                turn_account=self.turn_account,
                operator_origin=self.origin,
                client_message_id=self.client_message_id,
                # Whose approval policy governs this turn (an agent request's target follows its lead's).
                requested_by_session=self.requested_by_session,
                runtime_registry=self.runtime_registry,
                runtime_signature=turn_context.runtime_signature,
                # Receipt-only: lets a refused reuse name the component that
                # moved (`resident_rebuild_component_*` on the turn record)
                # rather than only reporting that the composite key changed.
                runtime_signature_components=turn_context.runtime_signature_digests,
                native_revision=self.native_revision_before,
                compression_threshold_tokens_override=getattr(
                    args, "compression_threshold_tokens", None
                ),
                compression_protect_first_n_override=getattr(
                    args, "compression_protect_first_n", None
                ),
                compression_protect_last_n_override=getattr(
                    args, "compression_protect_last_n", None
                ),
                provider_override=model_selection.get("effective_provider"),
                model_override=model_selection.get("effective_model"),
                # This chat's effort, else the instance's (None = inherit the
                # runtime default). Applied to the model call by the transport;
                # unsupported/absent values fall back to the default.
                reasoning_effort=(model_selection.get("chat_reasoning_effort")
                                  or getattr(self.instance, "reasoning_effort", None)),
                surface_prompt=getattr(args, "surface_prompt", "") or "",
                interrupted=bool(getattr(args, "interrupted", False)),
                max_wall_seconds=relay_wall_seconds,
                qa_turn_overrides=getattr(self, "qa_turn_overrides", None),
                # C8: the legacy `chat.delta` lane is RETIRED (ruling 0 — one
                # wire shape per token). Deltas ride the v2 `segment.delta` frame
                # only; the emitter runs every frame inside the captured request
                # context, so worker-thread deltas keep their serve request id.
                # A turn that streams no frames still hands the runner a
                # callback: the first-reply-text stamp, and nothing else. Without
                # it a non-``--stream`` turn (the argv fallback lane) recorded no
                # ``provider_first_byte`` (h-turn1-again).
                stream_callback=(
                    stream_emitter.delta
                    if getattr(args, "stream", False)
                    else stream_emitter.first_reply_text
                ),
                # C8: pre-trace acks are presentation-only. The emitter turns the
                # payload into a v2 `turn.ack` stream frame — never a SessionDB
                # row, never a turn-store element; replay never shows it.
                pre_trace_callback=stream_emitter.ack,
                trace_callback=self._stream_progress,
                agent_ready_callback=self._agent_ready_for_steer,
                preloaded_skill_prompt=turn_context.skill_preload_prompt,
                workspace_agents_content=turn_context.workspace_agents_content,
                # Where the turn runs (G6), resolved ONCE by the turn context from the
                # loaded AGENTS.md pointer and the primary slot (D1.12 S1).
                workdir=turn_context.workdir,
                slot_bindings=turn_context.slot_bindings,
                situational_hud_content=self.situational_hud_content,
                turn_id=self.stream_emitter.turn_id,
            )
        finally:
            relay_policy.RELAY_CHAIN.reset(_relay_chain_token)
            relay_policy.RELAY_DEADLINE.reset(_relay_deadline_token)
            relay_policy.RELAY_PARENT_TURN.reset(_relay_parent_token)
        # The model turn is over — every token that was going to arrive has.
        # Only reached when the run RETURNED; a turn that raised (wall budget,
        # provider failure) leaves `stream_done` absent, and with it the Stage 4
        # overlap count whose window it defines.
        self.turn_phases.mark("stream_done")

    def _fold_profile_timing(self) -> None:
        """The turn's timing superset of the runner's own, and the overlap receipts."""

        turn_phases = self.turn_phases
        # A COPY, not the runner's dict: the handler folds its own Stage-4
        # measurement in below, and the live result frame further down reads
        # ``chat_result.profile_timing`` directly. Copying keeps the frame the
        # runner's own accounting, byte-for-byte as it was, while the DURABLE
        # RECORD carries the turn's — which is a superset, and which is where
        # Stage 4's receipt was asked for.
        _profile_timing = dict(getattr(self.chat_result, "profile_timing", None) or {})
        # chat-turn-prep Stage 4: the handler's SessionDB open, folded into the
        # same block the runner's phases ride. ``safe_turn_profile_timing``
        # admits any ``*_ms`` int, so this needs no schema change — but it is
        # bounded there rather than trusted from here. It arrives on the turn
        # PLAN, which is the declared boundary between the phase that paid this
        # cost and this one. ABSENT when the plan carried no measurement (an
        # unavailable store returns before the plan is built), never a zero.
        _session_db_open_ms = getattr(self.plan, "session_db_open_ms", None)
        if isinstance(_session_db_open_ms, int) and not isinstance(
            _session_db_open_ms, bool
        ):
            _profile_timing["session_db_open_ms"] = _session_db_open_ms
        # chat-turn-prep Stage 6 item 2: the pre-admit sub-spans, folded BESIDE
        # it and for the same reason. ``context_built`` and
        # ``observability_built`` are one number each on the phase block, and
        # §0.3 had to profile a sandbox copy of the live root to learn that
        # ≥ 60 % of both is one skill-directory walk performed three ways.
        # Stage 8's remedy is judged on these keys, so they have to be on the
        # record the re-take reads. Absent for a span nobody measured.
        _profile_timing.update(self.pre_admit_timings)
        # CP-7: WHICH bundle key component moved on this turn. The names only —
        # every value in that key material is a content hash, a session id, a
        # store path or a permission record, and the same disclosure rule
        # ``ChatLaneBundle.degraded`` follows applies here.
        for _component in _visibility_bundle_rebuild_components(
            self.bundle_diff_cursor
        ):
            _profile_timing[
                f"visibility_bundle_rebuild_component_{_component}"
            ] = 1
        # Cold/warm, from the runner's own receipt rather than a guess here.
        # `resident_actor_reused` is written by the resident-actor registry on
        # every acquire; a turn whose runner reported none (no registry on this
        # path) leaves `agent_init_cold` ABSENT rather than claiming either.
        turn_phases.flag(
            "agent_init_cold",
            (not bool(_profile_timing.get("resident_actor_reused")))
            if "resident_actor_reused" in _profile_timing
            else None,
        )
        # Which construction the flag reports (RT-TURN-AGENT-INIT-COLD-ALWAYS-TRUE): a turn with no
        # resident registry reads cold every time, and says so here.
        turn_phases.label("agent_init_source", _agent_init_source(_profile_timing))
        # chat-turn-prep Stage 6 (CP-2): a competitor for the turn's GIL.
        # §0.2 measured a chat-open actor prewarm for the operator's OWN root
        # running 5,750 ms across the entire pre-admit span of turn 1, with the
        # record saying nothing about it. Recorded here, decided on nowhere.
        turn_phases.count(
            "prewarm_overlapped",
            _prewarm_constructions_overlapped(
                turn_phases, until_ms=turn_phases.get("stream_done")
            ),
        )
        self.profile_timing = _profile_timing

    def _attach_turn_results(self) -> None:
        """Attach the turn's results to the one observability row, and persist it."""

        chat_result = self.chat_result
        turn_context = self.turn_context
        final_model_input = (getattr(chat_result, "raw", {}) or {}).get("model_input_observability")
        # C1 build-once: the row was built ONCE before the turn (record-at-
        # injection: history, skills, context files, the very situational_hud
        # dict rendered into the fed block). Attach the turn's results onto that
        # object instead of a full rebuild — the pre-C1 second build re-read
        # SessionDB history and re-scanned the skill catalog per turn. The
        # metered turn_usage is recorded at the injection site next to the
        # context it describes (never key-matched back on later).
        resolvers = turn_resolvers_of(self)
        prompt_context = resolvers.attach_prompt_observability_turn_results(
            self.prompt_context,
            final_model_input=final_model_input,
            model_selection=self.model_selection,
            turn_usage=resolvers.turn_usage_from_result(chat_result),
            trace_events=self.trace_payloads,
            persona=self.persona,
        )
        if turn_context.skills.missing:
            prompt_context["queued_skill_load_errors"] = [
                {
                    "name": safe_assignment_token(skill) or str(skill),
                    "status": "missing",
                    "source": "queued_next_turn_skill",
                }
                for skill in turn_context.skills.missing
            ]
        self.prompt_context = prompt_context
        persist_tool_turn_actual(
            persona_id=self.normalized_persona,
            session_id=self.session_id,
            # task_id/goal_id intentionally not passed: defaulted kwargs whose
            # only source on this path was the retired mission lane.
            turn_id=safe_assignment_token(self.client_message_id),
            model_input=prompt_context.get("final_model_input"),
        )
        watch = getattr(self, "worktree_watch", None)
        if watch is not None:
            watch.finish()
        # RT-PROJECT-CHAT-TURN-LOGS: a chat shared into a workspace appends this turn's lines to its
        # turn log, off this thread; never raises, a failure retries from its cursor next turn.
        try:
            from agent_runtime.chats import export_after_turn

            export_after_turn(self.session_db, self.session_id,
                              persona_instance_id=getattr(self.instance, "id", None),
                              workspace_id=getattr(self.instance, "workspace_id", None))
        except Exception as exc:
            import logging

            logging.getLogger(__name__).warning("workspace_chat.export_hook_failed: %s", type(exc).__name__)
        try:
            resolvers.persist_prompt_observability_context(prompt_context)
        except Exception as persist_exc:
            self.prompt_context = {
                **prompt_context,
                "observability_persist_error": safe_assignment_text(type(persist_exc).__name__, limit=80),
            }


def _agent_init_source(profile_timing: dict) -> str | None:
    """``agent_init_source`` off the runner's timing; ``None`` (absent) when it reported nothing."""

    if "resident_actor_reused" not in profile_timing:
        return None
    if profile_timing.get("resident_actor_reused"):
        return "resident"
    # MUTATION: return "constructed" here and test_mission_chat_turn_phase_attribution's no-registry turn reddens.
    return "constructed_no_registry" if profile_timing.get("resident_registry_absent") else "constructed"
