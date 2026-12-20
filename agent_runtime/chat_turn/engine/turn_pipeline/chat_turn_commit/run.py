"""``TurnCommit`` phases from ``context_built`` to ``stream_done``: build, observe, stream, run the model.

Separate because this is the half of the turn that crosses the provider
boundary. Everything before it can still answer from the journal; everything
after it settles what the provider returned (``settle``).
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from agent_runtime.running_work import relay_policy
from agent_runtime.vocabulary import emit_json
from agent_runtime.chat_turn.engine.mission_chat_phase_hooks import on_request_sent
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import (
    transition_mission_chat_turn,
)
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    MissionChatTurnPersistOutcome,
    TURN_STATE_EXECUTING,
    TURN_STATE_PENDING,
)
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.agents import GPTPersonaRuntime
from agent_runtime.skills import revalidate_served_roots
from agent_runtime.chat_turn.record.tool_turn_history import persist_tool_turn_actual
from agent_runtime.chat_turn.engine.turn_attendance import attended_for_requester
from ..chat_turn_instruments import (
    _prewarm_constructions_overlapped,
    _visibility_bundle_rebuild_components,
)
from ..chat_history_writes import (
    _persona_chat_fault_injection,
)

__layer__ = "lanes"
__all__ = ["_RunPhases"]

logger = logging.getLogger(__name__)

#: The roots a turn's ``TurnRootRegistries`` served from the process cache are re-walked once its request
#: has left: the turn that makes the map registers the skills feature's re-walk on ``request_sent``.
on_request_sent(revalidate_served_roots)








def turn_resolvers_of(commit) -> Any:
    """The turn's :class:`MissionChatTurnResolvers`, composed once per turn from the door's bound composer.

    The context build composes them first; a phase that runs before it (or a settle after a refusal)
    composes them here. Unbound, ``bound_turn_resolvers`` raises: the turn fails loudly.
    """

    resolvers = getattr(commit, "turn_resolvers", None)
    if resolvers is None:
        from agent_runtime.chat_turn.engine.mission_chat_slots import bound_turn_resolvers

        resolvers = commit.turn_resolvers = bound_turn_resolvers()
    return resolvers


class _RunPhases:
    """The ``TurnCommit`` methods that build the turn and run it through the provider."""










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
                api_mode_override=model_selection.get("effective_api_mode"),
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
        # turn log, off this thread (``export_after_turn``, a turn-ended listener); never raises, a failure
        # retries from its cursor next turn.
        try:
            from agent_runtime.chat_turn.engine.turn_listeners import announce_turn_ended

            announce_turn_ended(self.session_db, self.session_id,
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
