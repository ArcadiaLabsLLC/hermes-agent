"""``TurnCommit`` phases for a raised run: record the failure and settle it as a typed terminal state.

Separate from ``settle`` because everything here runs on a turn whose provider call raised or was refused;
the returned-reply path (commit natively, project) stays in ``settle``.
"""

from __future__ import annotations



import logging
from typing import Any

from agent_runtime.chat_turn.engine import turn_budget as _turn_budget
from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState
from agent_runtime.chat_turn.engine.turn_failure_classification import classify_turn_failure
from agent_runtime.chat_turn.engine.provider_refusal_verdict import refusal_never_left_hermes
from agent_runtime.chat_turn.engine.operator_images import with_media_lines
from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY as MISSION_CHAT_TURN_PHASES_KEY
from agent_runtime.chat_turn.engine.mission_chat_turns.journal import transition_mission_chat_turn
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    MissionChatTurnPersistOutcome,
    TURN_STATE_BUDGET_EXHAUSTED,
    TURN_STATE_INTERRUPTED,
    TURN_STATE_PROVIDER_REFUSED,
    turn_facts,
)
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats import PersonaChatPersistenceError
from agent_runtime.chat_turn.engine.run_budget import turn_run_budget_metadata
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
)
from ..chat_history_writes import (
    _append_persona_operator_turn,
    _chat_turn_tool_names,
    _persona_chat_existing_turn,
)
from ..chat_reply_stamps import _stamp_reply_media, _stamp_turn_visibility
from .run import turn_resolvers_of

__layer__ = "lanes"
__all__ = ["_FailurePhases"]

logger = logging.getLogger(__name__)


class _FailurePhases:
    """The ``TurnCommit`` methods that settle a raised or refused run (and a failed projection)."""

    def _record_failure(self, exc, turn_outcome) -> Any:
        """The typed terminal journal state for a raised run; ``None`` when nothing crossed the boundary."""

        stream_emitter = self.stream_emitter
        wall_budget_exceeded = (
            turn_outcome.execution_state is ExecutionState.BUDGET_EXHAUSTED
        )
        refusal = turn_outcome.provider_refusal
        if wall_budget_exceeded:
            budget_block = dict(getattr(exc, "wall_budget", None) or {})
            checkpoint_summary = _turn_budget.synthesize_checkpoint_summary(
                None, tool_names=_chat_turn_tool_names(stream_emitter.elements)
            )
            state = TURN_STATE_BUDGET_EXHAUSTED
            metadata = {
                "budget_exhausted": True,
                "budget_trigger": safe_assignment_token(
                    budget_block.get("trigger")
                )
                or "wall_budget_hard_wall",
                "budget_summary": safe_assignment_text(str(exc), limit=400),
                "stored_reply": checkpoint_summary,
                # However far the turn got. A wall-budget death usually
                # HAS provider_first_byte (the agent replied, then ran out
                # of clock) and never has stream_done — the two together
                # are what say "the tokens were flowing when the wall
                # closed", which no prose line has ever said.
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
            }
        elif refusal is not None:
            state = TURN_STATE_PROVIDER_REFUSED
            metadata = {
                "provider_refusal": refusal.as_dict(),
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
            }
        elif self.provider_submitted:
            # The run raised after the provider boundary and nothing proves what
            # the model did: the one terminal state, its ``provider_submitted``
            # fact (written at the boundary) kept. A non-wall budget trip (read/
            # search loop, api calls, tokens) settles here too.
            state = TURN_STATE_INTERRUPTED
            metadata = {
                MISSION_CHAT_TURN_PHASES_KEY: self.turn_phases.snapshot(),
            }
        else:
            return None
        return transition_mission_chat_turn(
            session_id=self.session_id,
            client_message_id=self.client_message_id,
            turn_id=stream_emitter.turn_id,
            elements=stream_emitter.elements,
            state=state,
            metadata={
                **metadata,
                # The WHOLE accounting block, verbatim. A raised run has no
                # result to carry it, so it rides the exception — and this
                # is the only place it can become durable, because a pure
                # chat turn writes no run record.
                **turn_run_budget_metadata(error=exc),
            },
        )

    def _transport_proven_unsent(self) -> bool:
        """Every physical attempt rode a hooked, traced transport and none sent a body; logs the receipt."""

        attempts = self.transport_attempts
        if attempts is None:
            return False
        attempts.log_receipt(self.stream_emitter.turn_id)
        return attempts.proven_unsent()

    def _keep_refused_message(self) -> None:
        """RT-REFUSED-CHAT-MESSAGE-NOT-STORED: a turn refused before any provider call keeps its message.

        The runtime writes the operator row with the turn (native continuity), so a turn that never
        reached an agent (``model_unset``, no provider) left only its refusal and a relaunch showed the
        refusal alone. Owner RULED 2026-11-09: the refused message is stored beside its refusal, by the
        explicit-append seam, once (a row the runtime already wrote for this id is kept as it is).
        """

        session_id = getattr(self, "active_session_id", None) or self.session_id
        if _persona_chat_existing_turn(
            session_db=self.session_db, session_id=session_id, client_message_id=self.client_message_id,
        ).get("operator"):
            return
        _append_persona_operator_turn(
            session_db=self.session_db,
            session_id=session_id,
            message=with_media_lines(self.chat_message, getattr(self, "user_image_paths", ())),
            client_message_id=self.client_message_id,
            relay_marker=getattr(self, "relay_sender_marker", None),
        )

    def _settle_failure(self, exc) -> int:
        """A raised run: settle it as the typed terminal state it is, and say so."""

        stream_emitter = self.stream_emitter
        stream_emitter.finish(state="failed")
        # A wall-budget death is NOT an ambiguous provider outcome: the harness
        # knows exactly why the turn stopped. Settle it as the typed terminal
        # `budget_exhausted` (no operator turn-resolve, never a frozen console
        # row) and hand back an honest synthesized account of what did run —
        # the live 2026-07-26 failure mode this replaces froze both ends of a
        # relay at `outcome_unknown` and cost a full re-brief.
        # ONE decision, made by the owned vocabulary rather than a nested
        # conditional spelled inline three times (state, kind, exit code).
        turn_outcome = classify_turn_failure(
            exc,
            provider_submitted=self.provider_submitted,
            # D2.02: a boundary crossed with no request started settles as the
            # typed `provider_unavailable` refusal, never `chat_turn_may_have_run`.
            request_started=self.provider_request_started,
            request_dispatched=(
                self.provider_request_dispatched or stream_emitter.provider_first_byte_seen
            ),
            # RT-PROVIDER-REQUEST-START (ruled 2026-10-21): positive "nothing left" evidence only.
            request_unsent=self._transport_proven_unsent(),
        )
        wall_budget_exceeded = (
            turn_outcome.execution_state is ExecutionState.BUDGET_EXHAUSTED
        )
        # The PROVIDER's own verdict, when it authored one. Same shape of fact
        # as the wall budget above — a KNOWN terminal cause — and it settles the
        # same way: terminal journal state, no turn-resolve, an honest sentence.
        # The 2026-09-11 incident is what this arm replaces: a Codex
        # `usage_limit_reached` 429 fell into the `outcome_unknown` row below,
        # and the operator was shown an abandon-and-resend banner for a request
        # that had never run.
        refusal = turn_outcome.provider_refusal
        provider_refused = refusal is not None
        failed_outcome = self._record_failure(exc, turn_outcome)
        if provider_refused and refusal_never_left_hermes(refusal.as_dict()):
            self._keep_refused_message()
        if self.runtime_registry is not None:
            self.runtime_registry.transition(self.session_id, "failed")
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": turn_outcome.execution_state,
            "error_kind": turn_outcome.error_kind,
            "persona_instance_id": self.instance.id,
            "persona_id": self.normalized_persona,
            "session_id": self.session_id,
            "root_chat_session_id": self.session_id,
            "client_message_id": self.client_message_id,
            "turn_id": stream_emitter.turn_id,
            "blocker": safe_assignment_text(str(exc), limit=240),
            "prompt_context_id": self.prompt_context["context_id"],
            # C3: failure frames carry the SAME slim block, never the full row.
            "prompt_observability": turn_resolvers_of(self).slim_chat_final_observability(self.prompt_context),
            "model_selection": self.model_selection,
            "next_expected": (
                "send a new client_message_id with a smaller scope or a larger --max-seconds; this turn is settled and needs NO turn-resolve"
                if wall_budget_exceeded
                else refusal.next_expected()
                if provider_refused
                else (
                    "this turn may have run and its id never runs again; check what it left behind, then send a new client_message_id"
                    if self.provider_submitted
                    else "retry this client_message_id; Hermes did not cross the provider boundary"
                )
            ),
        }
        if provider_refused:
            data.update(
                {
                    "provider_refused": True,
                    "journal_state": TURN_STATE_PROVIDER_REFUSED,
                    # The typed block, so no consumer has to read the blocker
                    # prose. `reason` is the provider's OWN code; the launcher
                    # chooses its copy from that and never from the message.
                    "provider_refusal": refusal.as_dict(),
                }
            )
        self._stamp_finalization(data)
        if wall_budget_exceeded:
            data.update(
                {
                    "budget_exhausted": True,
                    "journal_state": TURN_STATE_BUDGET_EXHAUSTED,
                    "wall_budget": dict(getattr(exc, "wall_budget", None) or {}),
                    "checkpoint_summary": _turn_budget.synthesize_checkpoint_summary(
                        None, tool_names=_chat_turn_tool_names(stream_emitter.elements)
                    ),
                }
            )
        if turn_outcome.error_kind == ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN:
            # The facts as the record holds them: the same block a resend refusal and the status read carry.
            record = mission_chat_turn_record(session_id=self.session_id, client_message_id=self.client_message_id)
            data.update({"journal_state": TURN_STATE_INTERRUPTED, **turn_facts(record)})
        if failed_outcome is not None and failed_outcome is not MissionChatTurnPersistOutcome.PERSISTED:
            data["turn_persist_outcome"] = failed_outcome.value
        mission_chat_emit(self.args, data, data["blocker"])
        return turn_outcome.exit_code

    def _projection_failed(self, exc) -> int:
        """The reply is durable but its projection failed: leave ``native_committed`` for a repair retry."""

        if self.terminal_outcome is not None:
            # The record is already settled; stdout may be mid-write, so a
            # second JSON object would corrupt the contract. Crash honestly.
            # (Called from inside the ``except`` that caught it, so a bare
            # ``raise`` re-raises the handled exception with its traceback.)
            raise
        self.stream_emitter.finish(state="failed")
        data = {
            "ok": False,
            "capability_id": "mission.chat.message",
            "execution_state": ExecutionState.FAILED,
            "error_kind": ChatErrorKind.CHAT_PROJECTION_INCOMPLETE,
            "persistence_operation": (
                exc.operation if isinstance(exc, PersonaChatPersistenceError) else None
            ),
            "persona_instance_id": self.instance.id,
            "persona_id": self.normalized_persona,
            "session_id": self.session_id,
            "root_chat_session_id": self.session_id,
            "active_session_id": self.active_session_id,
            "client_message_id": self.client_message_id,
            "turn_id": self.stream_emitter.turn_id,
            "reply": self.reply_text,
            "blocker": safe_assignment_text(str(exc), limit=240),
            "prompt_context_id": self.prompt_context["context_id"],
            # C3: same slim block on this failure lane too, so the peek's live
            # fallback (situational HUD + turn usage) still resolves when the
            # agent replied but the record settle failed.
            "prompt_observability": turn_resolvers_of(self).slim_chat_final_observability(self.prompt_context),
            "model_selection": self.model_selection,
            "next_expected": "retry this client_message_id to repair projection from the native committed reply",
        }
        # The guarded block starts AFTER the run returns and after `reply_text`
        # is derived from it, so both names are bound on every path that
        # reaches this handler: a projection failure gets the same evidence the
        # success payload would have had. What failed here is persistence, not
        # the turn — the reply may well be real and visible, and saying so is
        # what lets a repair retry be told apart from a silent turn.
        _stamp_turn_visibility(data, self.reply_text, chat_result=self.chat_result)
        _stamp_reply_media(data, self.reply_text, self.args)
        self._stamp_finalization(data)
        mission_chat_emit(self.args, data, data["blocker"])
        return 2
