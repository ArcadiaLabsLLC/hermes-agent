"""``TurnCommit`` phases ``context_built`` and ``observability_built``: build the turn's prompt context and observe it.

Separate from ``run`` because everything here only reads and assembles what the provider call will be given;
nothing in it crosses the provider boundary.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from agent_runtime.chat_turn.engine.operator_files import with_file_lines
from agent_runtime.running_work import relay_policy
from agent_runtime.chats import is_auxiliary_chat
from agent_runtime.runtime_config import resolve_mission_chat_turn_seconds
from agent_runtime.observability import ContextBuildLaps
from agent_runtime.chat_turn.engine.mission_chat_workdir import RUN_WORKDIR_ARG
from agent_runtime.chat_turn.engine.chat_turn_redo import redone_message_ids
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import is_turn_message, mission_chat_turn_records
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.chats import persona_chat_runtime_registry, safe_native_history
from agent_runtime.skills import TurnRootRegistries
from agent_runtime.vocabulary import list_flag_or_empty
from agent_runtime.chat_turn.engine.turn_attendance import attended_for_requester
from ..chat_turn_instruments import _safe_pre_admit_timings
from ..chat_history_writes import (
    _resolve_relay_sender_marker,
)
from agent_runtime.chats import (
    persona_chat_native_history,
    persona_chat_native_revision_of_read,
    persona_chat_native_tip,
    chat_session_model_config,
)

from .run import turn_resolvers_of

__layer__ = "lanes"
__all__ = ["_ContextPhases"]

logger = logging.getLogger(__name__)


def _turn_skill_resolver(root_registries: dict[str, Any], make_resolver: Callable[..., Any]) -> Any:
    """The turn lane's prompt-observability resolver, built around ONE walk.

    chat-turn-prep CP-5. Until Stage 8 the turn lane passed no resolver at all,
    so ``mission_chat_prompt_observability`` constructed a bare one per call —
    every memo on it cold, and its registry map empty, which is why the row
    re-walked every skill root the preload policy had just walked.

    ``None`` on any failure, which restores exactly the pre-Stage-8 behaviour:
    the row builds its own resolver and pays its own walk. A turn must not fail
    because an optimisation could not be constructed. *make_resolver* is the turn's
    ``skill_observability_resolver`` (its resolvers, handed in from above chat-turn).
    """

    try:
        return make_resolver(root_registries=root_registries)
    except Exception:
        return None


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


class _ContextPhases:
    """The ``TurnCommit`` methods that build the turn's context and its prompt-observability row."""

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
