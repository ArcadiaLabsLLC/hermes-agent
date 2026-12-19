"""``TurnCommit`` phases after the model returns or raises: settle a failure, commit, project.

Separate because everything here runs on a turn whose provider outcome is
already KNOWN — a returned reply to commit natively and project, or a raised
run to settle as a typed terminal state. Nothing here calls the provider.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import logging
from collections import Counter
from typing import Any

from agent_runtime.chats import auxiliary_result_metadata, is_auxiliary_chat
from agent_runtime.chat_turn.engine.mission_chat_outcome import ExecutionState
from agent_runtime.chat_turn.engine.mission_chat_finalization import FinalizationWarningKind
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY as MISSION_CHAT_TURN_PHASES_KEY
from agent_runtime.chat_turn.engine.mission_chat_turn_timing import (
    TURN_TIMING_KEY as MISSION_CHAT_TURN_TIMING_KEY,
    turn_timing_block,
)
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import transition_mission_chat_turn
from agent_runtime.providers import MODEL_ROUTE
from agent_runtime.chat_turn.record.turn_outcome import TURN_OUTCOME_KEY as MISSION_CHAT_TURN_OUTCOME_KEY
from agent_runtime.chat_turn.engine.mission_chat_turns.journal_metadata import TURN_PROFILE_TIMING_KEY as MISSION_CHAT_TURN_PROFILE_TIMING_KEY
from agent_runtime.chat_turn.engine.mission_chat_workdir_words import TURN_WORKDIR_KEY as MISSION_CHAT_TURN_WORKDIR_KEY
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    MissionChatTurnPersistOutcome,
    TURN_STATE_NATIVE_COMMITTED,
    TURN_STATE_PROJECTED,
)
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chat_turn.engine.reply_cut_off import CUT_OFF_KEY, reply_cut_off
from agent_runtime.chat_turn.engine.run_budget import turn_run_budget_metadata
from agent_runtime.vocabulary import WorkerSessionState
from agent_runtime.chat_turn.record.turn_outcome import VERDICT_FAILED
from agent_runtime.chat_turn.record.turn_visibility import TurnVisibility, printable_reply_text
from agent_runtime.chat_turn.record.turn_usage import TURN_USAGE_KEY, turn_usage_block
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
    publish_persona_chat_metadata_event,
    publish_persona_chat_projection_event,
)
from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text
from ..chat_history_writes import (
    _mirror_persona_chat_message,
    _persona_chat_fault_injection,
    stored_turn_row_ids,
)
from ..chat_reply_stamps import _stamp_reply_media, _stamp_turn_visibility
from ..chat_request import (
    _mission_chat_clarify_request_payload,
    _settle_mission_chat_clarify_binding,
)
from agent_runtime.chats import persona_chat_native_read, persona_chat_native_revision_of_read
from ..chat_target import _maybe_auto_title_persona_chat
from .run import turn_resolvers_of

logger = logging.getLogger(__name__)


def _log_turn_outcome(turn_id: str, block: dict[str, Any]) -> None:
    """The turn-outcome receipt: a grep-able log line, never a key on the terminal frame."""

    tests, commits = block.get("tests") or [], block.get("commits") or []
    verdicts = Counter(row.get("verdict") for row in tests)
    logger.info(
        "turn_outcome turn=%s tests=%d failed=%d commits=%d pushed=%d files=%d truncated=%s",
        turn_id, len(tests), verdicts[VERDICT_FAILED], len(commits),
        sum(row.get("pushed") is True for row in commits), len(block.get("files") or []),
        bool(block.get("truncated")),
    )

__layer__ = "lanes"
__all__ = ["_SettlePhases"]


class _SettlePhases:
    """The ``TurnCommit`` methods that settle what the provider returned or raised."""





    def _budget_metadata(self) -> dict[str, object]:
        """What bounded this turn, for the native-commit record; the checkpoint provenance when one engaged."""

        # Graceful checkpoint: the wall budget ended this turn, but it ended it at a
        # boundary and the agent still produced a real, durable reply. That reply
        # MUST project like any other (the whole point of the checkpoint), so the
        # journal keeps its normal native_committed -> projected walk; the
        # budget provenance rides the record metadata and the terminal frame so
        # "why is this reply a checkpoint?" is answerable from the record.
        budget_checkpoint = (getattr(self.chat_result, "raw", None) or {}).get(
            "wall_budget_checkpoint"
        )
        budget_checkpoint = budget_checkpoint if isinstance(budget_checkpoint, dict) else None
        budget_engaged = bool(budget_checkpoint and budget_checkpoint.get("engaged"))
        self.budget_checkpoint = budget_checkpoint
        self.budget_engaged = budget_engaged
        budget_metadata: dict[str, object] = {
            # UNCONDITIONAL, unlike the checkpoint provenance below: the accounting
            # block is the answer to "what bounded this turn?" and an UNTRIPPED turn
            # answers it too ("nothing did, and here is the headroom"). Gating it on
            # `budget_engaged` would keep exactly the pre-2026-07-27 blindness — a
            # turn that stopped at its bound and one that finished with room to
            # spare would again be indistinguishable from the record. Yields {} when
            # the run declared no budget at all, so absence still means absence.
            **turn_run_budget_metadata(result=self.chat_result),
            **(
                {
                    "budget_exhausted": True,
                    "budget_trigger": safe_assignment_token(budget_checkpoint.get("trigger"))
                    or "wall_budget_checkpoint",
                    "budget_summary": safe_assignment_text(
                        f"wall budget checkpoint: "
                        f"{budget_checkpoint.get('remaining_at_checkpoint_seconds')}s left of "
                        f"{budget_checkpoint.get('total_seconds')}s when new tool work stopped",
                        limit=400,
                    ),
                }
                if budget_engaged
                else {}
            ),
        }
        return budget_metadata

    def _commit_native(self) -> None:
        """The reply is durable in SessionDB: journal it ``native_committed`` and mirror it. Marks ``native_committed``."""

        session_db = self.session_db
        session_id = self.session_id
        runtime_registry = self.runtime_registry
        stream_emitter = self.stream_emitter
        # ``printable_reply_text``: a model that returned nothing leaves upstream's "(empty)"
        # sentinel (or its explainer sentence) here; that is no reply, and the turn settles
        # silent through ``turn_visibility`` (RT-EMPTY-MODEL-REPLY-SETTLES-AS-A-REPLY).
        reply_text = redact_persona_chat_text(printable_reply_text(
            getattr(self.chat_result, "final_response", "") or "", raw=getattr(self.chat_result, "raw", None)))
        # Stamp, then read (lineage-stamp S3): the read is the revision's input AND the
        # history the resident actor hands the next turn while the stamp holds.
        native_stamp, active_session_id, native_history = persona_chat_native_read(session_db, session_id)
        native_revision = persona_chat_native_revision_of_read(
            session_db, session_id, active_session_id, native_history)
        self.reply_text = reply_text
        self.active_session_id = active_session_id
        self.native_revision = native_revision
        # MUTATION: leave this unset and test_a_turns_end_frames_name_the_rows_the_history_read_draws reddens.
        self.stored_row_ids = stored_turn_row_ids(
            native_history, self.client_message_id, session_db=session_db if self.origin else None,
            session_id=session_id,
        )
        run_budget_block = self._budget_metadata()
        if runtime_registry is not None:
            runtime_registry.finish(
                session_id,
                active_session_id=active_session_id,
                revision=native_revision,
                native_snapshot=(native_stamp, active_session_id, native_history),
            )
        self.turn_phases.mark("native_committed")
        route = self.transport_attempts.reply_route if self.transport_attempts is not None else None
        _settled = transition_mission_chat_turn(
            session_id=session_id,
            client_message_id=self.client_message_id,
            turn_id=stream_emitter.turn_id,
            state=TURN_STATE_NATIVE_COMMITTED,
            elements=stream_emitter.elements,
            metadata={
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
                "root_chat_session_id": session_id,
                "active_session_id": active_session_id,
                "continuity_runtime": (
                    runtime_registry.observation(session_id, owning_process=True)
                    if runtime_registry is not None
                    else {
                        "runtime_state": "unknown",
                        "runtime_observer_id": "external_cli",
                    }
                ),
                "native_revision": native_revision,
                "native_committed": True,
                **({"native_assistant_message_id": row_id}
                   if reply_text and (row_id := self.stored_row_ids.get("reply_row_id")) else {}),
                **({MODEL_ROUTE: route} if route and reply_text else {}),
                # Persist with the native receipt, before the external owner receives
                # a callback. A crash must not lose a committed clarify question.
                **auxiliary_result_metadata(self.instance.id, session_id, getattr(self.chat_result, "raw", None)),
                "stored_reply": reply_text,
                # A reply hermes stopped continuing at its limit, on the record a reload reads.
                **self._cut_off_block(),
                **run_budget_block,
                # The runner's per-run timing breakdown, riding the SAME persist as
                # the run-budget block above and bounded by the same store-side
                # sanitizer (`mission_chat_turns.safe_turn_profile_timing`: `*_ms`
                # ints, `resident_actor_reused`, `resident_rebuild_*`, nothing
                # else). The phase block spans profile bootstrap in ONE number
                # (`write_ahead → agent_ready`); this says which part of it was
                # runtime resolution, MCP admission, or agent construction, so a
                # prep-cost remedy has a before/after receipt on the record instead
                # of a log-grep. Absent when the runner reported nothing — an empty
                # dict would claim an accounting nobody took.
                **(
                    {MISSION_CHAT_TURN_PROFILE_TIMING_KEY: dict(self.profile_timing)}
                    if self.profile_timing
                    else {}
                ),
                # Where the turn ran: the runner's workdir receipt, on the DISK record only
                # (`mission_chat_turns.safe_turn_workdir` bounds it; the terminal frame and the
                # history rows a Look device reads never carry it — it is an absolute local path).
                **self._workdir_block(),
            },
        )
        self._route_turn_write(_settled, step="native_commit")
        self.output_origin = None
        if (self.origin and reply_text and self.stored_row_ids.get("reply_row_id")
                and _settled is MissionChatTurnPersistOutcome.PERSISTED):
            from agent_runtime.chats import verified_turn_account

            account = verified_turn_account(session_db, session_id, self.args)
            if self.origin == self._operator_origin(account):
                self.output_origin = self.origin
        # The reply is durable in SessionDB (the runtime persisted it natively) and
        # in the turn journal — so mirror it now, at the one point on this lane that
        # KNOWS a real recorded reply exists. Deduped on (role, client_message_id),
        # which is what makes the recovery/replay walks above safe to re-enter.
        _mirror_persona_chat_message(
            session_db=session_db,
            session_id=session_id,
            role="assistant",
            text=reply_text,
            client_message_id=self.client_message_id,
            turn_id=stream_emitter.turn_id,
        )

    def _workdir_block(self) -> dict[str, Any]:
        """``{mission_chat_workdir: <receipt>}`` when the runner reported one (``persona_runtime``), else {}."""

        receipt = (getattr(self.chat_result, "raw", None) or {}).get(MISSION_CHAT_TURN_WORKDIR_KEY)
        return {MISSION_CHAT_TURN_WORKDIR_KEY: receipt} if receipt else {}

    def _cut_off_block(self) -> dict[str, str]:
        """``{cut_off: <cause>}`` when the run stopped its reply short (``agent_runtime.chat_turn.engine.reply_cut_off``), else {}."""

        cause = reply_cut_off(getattr(self.chat_result, "raw", None))
        return {CUT_OFF_KEY: cause} if cause else {}

    def _return_instance_to_idle(self) -> None:
        # Token accounting: NONE here, on purpose. This lane runs the agent
        # natively bound to the chat session (mission_chat_reply receives
        # session_id=active_session_id with persist_agent_session=True), so
        # conversation_loop/codex_runtime already record every API call's usage
        # onto the bound session row. Adding the turn totals again via
        # _update_persona_chat_token_counts double-counted every counter
        # (input/output/cache/reasoning/api_call_count) at exactly 2x — the
        # per-call runtime writes are the single usage authority on this lane.
        # The scratch-session assignment lane (session_id=None) keeps its
        # explicit post-turn write.
        instance = self.instance
        try:
            if not is_auxiliary_chat(instance.id, self.session_id):
                # FIELD-scoped, on a fresh read: ``self.instance`` was loaded at
                # admission, and writing that whole copy back reverted a model
                # pick made mid-turn (2026-10-01, see ``PersonaInstanceStore.update``).
                self.instance = self.instance_store.patch_fields(
                    instance.id,
                    active_run_id=None,
                    current_assignment_id=None,
                    state=WorkerSessionState.IDLE,
                    default_chat_session_id=self.session_id,
                )
        except Exception as instance_commit_exc:
            # NOT silent any more. This write is what returns the agent to idle
            # and repoints its default thread; swallowing its failure is why a
            # cockpit could render an agent ``busy`` forever after a completed
            # turn with nothing anywhere saying so. It still must not fail the
            # turn — the reply is durable — so it becomes a typed warning.
            self._warn(
                FinalizationWarningKind.INSTANCE_STATE_COMMIT_FAILED,
                type(instance_commit_exc).__name__,
                step="return_instance_to_idle",
            )

    def _settle_clarify(self) -> Any:
        """Settle the question this turn answered, THEN mint a ticket for any it asks."""

        # Clarify accounting, in this order and only now that the reply is
        # durable: SETTLE the question this turn answered before MINTING a
        # ticket for any question it asks. Reversed, the tokenless settlement
        # would find the ticket this very turn just created and mark a brand-new
        # question answered by the turn that asked it.
        self.clarify_binding = _settle_mission_chat_clarify_binding(
            self.clarify_binding,
            session_id=self.session_id,
            client_message_id=self.client_message_id,
            explicit_session_id=self.stated_session_id,
        )
        return _mission_chat_clarify_request_payload(
            self.chat_result,
            session_id=self.session_id,
            persona_id=self.normalized_persona,
            persona_instance_id=self.instance.id,
            client_message_id=self.client_message_id,
            turn_id=self.stream_emitter.turn_id,
            requested_by_session=self.requested_by_session,
            # ``peer:<install id>`` on a turn a paired machine sent: who may answer by token.
            # MUTATION: drop this line and test_a_far_question_answered_by_token_lands_in_its_own_thread reddens.
            requested_by=getattr(self.args, "requested_by", None),
        )

    def _success_payload(self, clarify_request) -> dict[str, Any]:
        """The terminal frame of a turn that replied."""

        args = self.args
        chat_result = self.chat_result
        session_id = self.session_id
        instance = self.instance
        budget_engaged = self.budget_engaged
        clarify_binding = self.clarify_binding
        # RO-7, built HERE and not inside the payload: the block is a COPY of
        # what the ledger record carries, so it is read off the same two
        # instruments the terminal persist below writes — `turn_phases` for the
        # marks and counters, the handler's `_profile_timing` superset for the
        # runner's durations. Built at commit, from the record's own numbers,
        # so the frame and the file can never disagree about a turn.
        turn_timing = turn_timing_block(
            phases=self.turn_phases.snapshot(), profile_timing=self.profile_timing
        )
        return {
            "ok": True,
            "protocol_version": 2 if self.stream else None,
            "capability_id": "mission.chat.message",
            "agent_profile_id": instance.id,
            "persona_instance_id": instance.id,
            "persona_id": self.normalized_persona,
            "session_id": session_id,
            "chat_session_id": session_id,
            "root_chat_session_id": session_id,
            # How this turn's thread was established: {fresh, reason,
            # predecessor_session_id}. A dispatching agent reads it to know
            # whether it just opened a task-scoped thread (and which thread that
            # supersedes) or continued an existing one — the same lineage the
            # session meta records as `_dispatched_from`.
            "session_established": self.session_established,
            # Clarify binding — a TOP-LEVEL SIBLING of session_established, not a
            # field inside it: that block's shape is pinned by contract, and
            # nesting here would break it. Present only when this turn presented
            # a clarify token or settled an open ticket; absent means neither
            # happened, which is the whole normal path. `bound_via` is the
            # adoption signal (`clarify_token` = the runtime bound it,
            # `session_id` = the caller named the right thread themselves,
            # `none` = they landed there by inheritance).
            **({"clarify_binding": clarify_binding} if clarify_binding else {}),
            "active_session_id": self.active_session_id,
            # S30: no task binding key, retired with the replay envelope's
            # copy above.
            "relay_chain": list(self.turn_relay_chain),
            "client_message_id": self.client_message_id,
            # The ids the history read gives this turn's person row and reply row (absent when not stored), so
            # Eternia swaps its live rows for the stored ones by id (RT-FU-EVERY-LIVE-CHAT-EVENT-NAMES-THE-STORED-ROW-IT-BECOMES).
            **self.stored_row_ids,
            # A checkpointed turn is a SUCCESS with a truncated scope, not a
            # failure: a real reply was produced and committed. `ok` stays true
            # so relay callers do not treat it as an error; the typed
            # `execution_state` + `budget_exhausted` flag carry the truncation,
            # and the operator is never told to run turn-resolve.
            "execution_state": (
                ExecutionState.BUDGET_EXHAUSTED
                if budget_engaged
                else ExecutionState.COMPLETED
            ),
            **(
                {
                    "budget_exhausted": True,
                    "wall_budget": self.budget_checkpoint,
                }
                if budget_engaged
                else {}
            ),
            "kind": "mission_chat_message",
            "intent_hint": safe_assignment_token(getattr(args, "intent_hint", None)) or "chat",
            "surface_prompt": safe_assignment_text(getattr(args, "surface_prompt", ""), limit=4000) or "",
            "limiting_wrapper_active": False,
            "reply": self.reply_text,
            # The reply stopped short and says nothing of it in words (``agent_runtime.chat_turn.engine.reply_cut_off``):
            # the typed cause a client renders beside it. Absent on every other reply.
            **self._cut_off_block(),
            # Structured clarify-back (non-blocking clarify tool on this lane):
            # when present, the agent is asking a question whose answer is the
            # operator's / caller's next message in this same session. The HUD
            # renders `choices` as pickable rows; agent_chat_send forwards it up
            # the relay so a briefed child can surface context only it has.
            # `clarify_token` rides inside it: echo that token back on the reply
            # and the runtime — not the model's memory for opaque ids — puts the
            # answer in this thread.
            "clarify_request": clarify_request,
            "turn_id": safe_assignment_token(self.client_message_id),
            "run_ids": [],
            "input_tokens": getattr(chat_result, "input_tokens", None),
            "output_tokens": getattr(chat_result, "output_tokens", None),
            "total_tokens": getattr(chat_result, "total_tokens", None),
            # h-think-tokens: the turn's reasoning_tokens / reasoning_ms, absent
            # when the provider reported no reasoning count.
            **dict(getattr(chat_result, "reasoning_window", None) or {}),
            # Turn latency accounting (see harness-serve brain note, 2026-07-08):
            # latency_ms is the whole runner.run wall; profile_timing carries the
            # per-phase breakdown (agent construct, provider dispatch, stream).
            # Without these, diagnosing a slow chat turn needs an in-process probe.
            "latency_ms": getattr(chat_result, "latency_ms", None),
            "profile_timing": dict(getattr(chat_result, "profile_timing", None) or {}) or None,
            # RO-7: the same numbers, joined and named for a person. The two
            # instruments above are the runner's own namespace and the record's
            # phase marks; this is the seven-key projection of them, and it is
            # what the launcher's `[MissionChatTiming]` line appends — so "where
            # did this turn's time go" is one grep instead of a script that
            # joins a diag line to a ledger file on the turn id. ABSENT when the
            # turn knew nothing, and each key absent when its own phase never
            # happened — never a zero. Additive: no key here moves and no
            # contract integer moves with it.
            **({MISSION_CHAT_TURN_TIMING_KEY: turn_timing} if turn_timing else {}),
            "resident_actor_reused": bool(
                (getattr(chat_result, "profile_timing", None) or {}).get(
                    "resident_actor_reused"
                )
            ),
            "rehydrated": not bool(
                (getattr(chat_result, "profile_timing", None) or {}).get(
                    "resident_actor_reused"
                )
            ),
            "prompt_context_id": self.prompt_context["context_id"],
            # C3 (2026-07-17): the terminal frame carries the turn's facts ONCE,
            # small — the slim typed subset (ruling §7.3), not the full ~26 KB
            # record-at-injection row. The launcher reads exactly these fields
            # off the live frame; the complete row stays on disk (persisted +
            # archived). Same slim shape on stream and non-stream (one dict).
            "prompt_observability": turn_resolvers_of(self).slim_chat_final_observability(self.prompt_context),
            "queued_skills_loaded": list(self.turn_context.skills.loaded),
            "queued_skills_missing": list(self.turn_context.skills.missing),
            "model_selection": self.model_selection,
            "next_expected": (
                "wall budget ran out: this is the agent's final checkpoint reply, "
                "already committed. Send a new client_message_id to continue "
                "(no turn-resolve required); raise --max-seconds or narrow the ask"
                if budget_engaged
                else "agent replied through the canonical Mission Control chat path; refresh Harness snapshot for transcript and Initial Chat Context"
            ),
        }

    def _project(self) -> int:
        """Return the agent to idle, settle clarify, journal ``projected``, emit the terminal frame. Marks ``projected``."""

        _persona_chat_fault_injection("after_native_commit")
        self._return_instance_to_idle()
        clarify_request = self._settle_clarify()
        data = self._success_payload(clarify_request)
        reply_text = self.reply_text
        _stamp_turn_visibility(data, reply_text, chat_result=self.chat_result)
        _stamp_reply_media(data, reply_text, self.args)
        self._stamp_finalization(data)
        stream_emitter = self.stream_emitter
        if self.output_origin and TurnVisibility.from_payload(data).is_visible:
            data["origin"] = self.output_origin
        stream_emitter.finish(
            state="completed",
            visible_reply=reply_text if TurnVisibility.from_payload(data).is_visible else "",
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
            total_tokens=data.get("total_tokens"),
            reasoning=dict(getattr(self.chat_result, "reasoning_window", None) or {}),
            row_ids=self.stored_row_ids,
            origin=data.get("origin"),
        )
        self.turn_phases.mark("projected")
        # What the turn left behind (agent_runtime.chat_turn.record.turn_outcome), on the terminal
        # record only; absent when the runner folded nothing.
        turn_outcome = getattr(self.chat_result, "turn_outcome", None)
        self.terminal_outcome = transition_mission_chat_turn(
            session_id=self.session_id,
            client_message_id=self.client_message_id,
            turn_id=stream_emitter.turn_id,
            elements=stream_emitter.elements,
            state=TURN_STATE_PROJECTED,
            metadata={
                # The complete block, on the terminal record. Every earlier
                # persist carried a prefix of it; this is the one a latency
                # audit reads.
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
                "projection_committed": True,
                "stored_reply": reply_text,
                "active_session_id": self.active_session_id,
                "native_revision": self.native_revision,
                **dict(getattr(self.chat_result, "reasoning_window", None) or {}),
                **({MISSION_CHAT_TURN_OUTCOME_KEY: turn_outcome} if turn_outcome is not None else {}),
                # Provider tokens (RT-TURN-RECORD-USAGE); absent when the runner reported none.
                **({TURN_USAGE_KEY: usage} if (usage := turn_usage_block(self.chat_result)) else {}),
            },
        )
        if isinstance(turn_outcome, dict):
            _log_turn_outcome(stream_emitter.turn_id, turn_outcome)
        if self.terminal_outcome is not MissionChatTurnPersistOutcome.PERSISTED:
            data["turn_persist_outcome"] = self.terminal_outcome.value
        else:
            publish_persona_chat_projection_event(
                session_id=self.session_id,
                client_message_id=self.client_message_id,
                turn_id=stream_emitter.turn_id,
                persona_id=self.normalized_persona,
                persona_instance_id=self.instance.id,
                active_session_id=self.active_session_id,
                native_revision=self.native_revision,
            )
        if self.write_ahead_outcome is not MissionChatTurnPersistOutcome.PERSISTED:
            data["turn_write_ahead_outcome"] = self.write_ahead_outcome.value
        # C3: `turn_elements` DROPPED from the terminal frame — the launcher
        # never decoded them (turn structure arrives via the incremental v2
        # frames), and the turn store is the element/replay authority for
        # reconnect. Emitting them here was a pure duplicate carriage.
        mission_chat_emit(
            self.args,
            data,
            f"mission chat reply for {self.normalized_persona}",
            stream=self.stream,
        )
        self._defer_auto_title()
        return 0

    def _defer_auto_title(self) -> None:
        # Auto-title is a SessionDB-only side effect that NOTHING in the emitted
        # frame depends on, and it costs a synchronous auxiliary-LLM RTT on a
        # session's first turn — an RTT that walks the whole provider-resolution
        # chain and can lazily pip-install a provider on the way (2026-08-09:
        # 46 seconds of it, ending in a 401 on a revoked OAuth token).
        #
        # It was already placed AFTER the terminal frame so that RTT stayed off
        # the last-delta -> chat.final critical path. That was necessary and not
        # sufficient: it still ran inside the chat-root lease, so for those 46
        # seconds the root REFUSED the operator's next send with ``chat_busy``
        # while his answer sat on screen. Post-emit is not the same boundary as
        # post-lease, and the operator experiences the second one.
        #
        # So it is packaged, not run. The caller invokes this thunk once the
        # ``with persona_chat_root_lease(...)`` block has exited; nothing inside
        # it touches turn or transcript state, so the root does not need to be
        # serialised for any of it. The internal try/except stays: the helper
        # already swallows, and ``run_once`` swallows too, but a raise from here
        # while the thunk is being BUILT (not run) would still reach the
        # crash-tail guard below and corrupt the one-JSON-object stdout
        # contract.
        session_db = self.session_db
        session_id = self.session_id
        message = self.message
        reply_text = self.reply_text
        normalized_persona = self.normalized_persona
        instance_id = self.instance.id

        def _deferred_auto_title() -> None:
            from agent_runtime.upstream_doors import session_store

            sessions = session_store(session_db).sessions
            title_before = sessions.get_title(session_id)
            _maybe_auto_title_persona_chat(
                session_db=session_db,
                session_id=session_id,
                user_message=message,
                assistant_response=reply_text,
            )
            if sessions.get_title(session_id) != title_before:
                from agent_runtime.chats import ConversationOwnerError, session_client_scope

                try:
                    owner = session_client_scope(session_record_row(session_db, session_id) or {})
                except ConversationOwnerError:
                    owner = "unreadable"  # not an account scope: only the unscoped operator hears it
                publish_persona_chat_metadata_event(
                    session_id=session_id,
                    persona_id=normalized_persona,
                    persona_instance_id=instance_id,
                    client_scope=owner,
                )

        try:
            self.deferred.defer(_deferred_auto_title)
        except Exception:
            pass

