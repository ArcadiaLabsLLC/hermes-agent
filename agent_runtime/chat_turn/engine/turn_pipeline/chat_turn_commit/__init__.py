"""The run-and-commit half of a mission-chat turn: ``TurnCommit``, one method per ledger phase.

``_mission_chat_commit_turn`` is the entry ``chat_turn_message`` calls under the
chat-root lease; it builds a ``TurnCommit`` and runs it. The phases are the
``turn_phases.mark`` names the ledger records
(``docs/agent-runtime-harness/05-chat-turn-lane.md``), in order:

* ``admit`` — bind the instance, then answer from any prior attempt of this id
  (a settled refusal, a projected reply, a transcript reply) or fall through;
* ``run`` — ``context_built``, ``observability_built``, ``emitter_created``,
  ``write_ahead`` and the provider call up to ``stream_done``;
* ``settle`` — a raised run's typed terminal state, a stopped run's ``interrupted``
  record (``stopped``), or ``native_committed`` then ``projected`` and the deferred
  auto-title.

The object's fields are the turn's locals; a phase reads what an earlier phase
set and never reaches back into the plan. Every durable write from
``open_chat`` onward is issued from here, so the lease that serialises a chat
root covers all of them.

Its modules:

- ``admit``: The phases before context is built: binds the instance and answers from any settled or replayable prior
  attempt of this turn id.
- ``context``: Builds the turn's prompt context and its observability record, without crossing the provider boundary.
- ``stream``: Opens the turn's protocol-v2 chat stream, writes the turn record ahead and publishes the turn's start.
- ``run``: Runs the turn across the provider boundary, from built context to the end of the model's stream.
- ``settle``: Settles a returned reply: commits it natively, projects it to the chat and logs the turn outcome.
- ``settle_failure``: Settles a run whose provider call raised or was refused as a typed terminal state.
- ``stopped``: Settles a run the operator stopped as an interrupted turn with its partial reply, not as an ordinary
  reply.
- ``turn_record``: Takes a turn's admission record once: who sent it, from where and when it started.
- ``leftover_steer``: Queues a steer the turn finished before absorbing as the chat root's next turn, and requeues
  steers a dead turn never delivered.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine.mission_chat_finalization import FinalizationWarning, FinalizationWarningKind
from agent_runtime.chat_turn.engine.mission_chat_turns.states import MissionChatTurnPersistOutcome
from agent_runtime.vocabulary import safe_assignment_text
from .admit import _AdmitPhases
from .context import _ContextPhases
from .run import _RunPhases
from .settle import _SettlePhases
from .settle_failure import _FailurePhases
from .stream import _StreamPhases
from .stopped import _StoppedPhases
from .turn_record import admit_turn_record

__layer__ = "lanes"
__all__ = [
    "TurnCommit",
    "_mission_chat_commit_turn",
]


class TurnCommit(
    _AdmitPhases, _ContextPhases, _StreamPhases, _RunPhases, _SettlePhases, _FailurePhases, _StoppedPhases
):
    """One mission-chat turn under the chat-root lease: the SOLE writer of its durable state."""

    def __init__(self, plan, deferred, presence) -> None:
        # The unpack is deliberate and load-bearing: each planned value keeps
        # the name the turn body has always used, so no phase reaches back into
        # the plan for a value an earlier phase might have replaced.
        self.plan = plan
        self.deferred = deferred
        self.presence = presence
        self.args = plan.args
        self.cfg = plan.cfg
        self.session_db = plan.session_db
        self.instance_store = plan.instance_store
        self.persona = plan.persona
        self.normalized_persona = plan.normalized_persona
        self.persona_instance_id = plan.persona_instance_id
        self.display_name = plan.display_name
        self.session_id = plan.session_id
        self.client_message_id = plan.client_message_id
        self.session_established = plan.session_established
        self.clarify_binding = plan.clarify_binding
        self.stated_session_id = plan.stated_session_id
        self.requested_by_session = plan.requested_by_session
        self.turn_relay_chain = plan.turn_relay_chain
        self.relay_chain_in = plan.relay_chain_in
        self.relay_deadline = plan.relay_deadline
        # The turn's monotonic timeline, anchored at handler entry (see the plan's
        # ``phases`` field). Marked below at the boundaries the operator's TTFT is
        # actually made of; serialized onto the record by the persists that already
        # happen. Nothing in this object reads a mark back to decide anything.
        self.turn_phases = plan.phases
        # TASK-ONE-TURN-RECORD: who sent this turn, from where, and when it was admitted — taken
        # here, once; the write-ahead's ``started_at``, the active-turn hand-off and both leftover
        # steer queues read it instead of re-reading the serve request (``turn_record.py``).
        self.turn_record = admit_turn_record(plan.args)
        # chat-turn-prep CP-7: the near end of the moved-key-component window,
        # sampled at the anchor by the plan phase (see the plan's own field).
        self.bundle_diff_cursor = plan.bundle_key_material_cursor
        # chat-turn-prep Stage 6 item 2: the two builders' sub-spans of the
        # pre-admit path, taken off the objects they ride out on and folded into
        # ``profile_timing`` beside ``session_db_open_ms``. Empty until each
        # builder returns, so a turn that dies before one of them records nothing
        # for it rather than a zero.
        self.pre_admit_timings: dict[str, int] = {}
        # ── finalization accounting ────────────────────────────────────────────
        # Bookkeeping that fails AFTER the reply is durable does not fail the turn —
        # and used to leave no trace at all. Two classes of silence lived here:
        #
        #   1. the instance-state commit (return the agent to idle, repoint its
        #      default chat thread) sat inside a bare ``except Exception: pass``, so
        #      a cockpit showing an agent stuck ``busy`` after a completed turn had
        #      no record anywhere of why;
        #   2. eight ``transition_mission_chat_turn`` calls DISCARDED their
        #      ``MissionChatTurnPersistOutcome``, so a skipped or rejected journal
        #      write (lock timeout, stale transition, invalid state) was
        #      indistinguishable from a clean one.
        #
        # Both now record a typed reason and ride the envelope as
        # ``finalization_warnings``. The key is ABSENT on a clean turn, so the wire
        # is unchanged for every healthy send — its presence is the whole signal.
        self.finalization_warnings: list[FinalizationWarning] = []
        self.provider_submitted = False
        # D2.02: did the request actually leave the process? Set by the runner's
        # agent-ready callback, the handoff to the model turn. A fact of its own,
        # never read off ``turn_phases`` (that instrument decides nothing).
        self.provider_request_started = False
        self.provider_request_dispatched = False
        self.transport_attempts = None
        # D2.04: the reply-less terminal turn this send re-runs, once admitted.
        self.retry_of: str | None = None
        # RT-CHAT-TURN-MODEL-AND-REDO: the delivered turn this send redoes on its own model, once admitted.
        self.redo_of: str | None = None
        self.terminal_outcome = None
        # The ids the history read gives this turn's stored rows, read once the reply is durable
        # (``chat_history_writes.stored_turn_row_ids``); the turn's end frames carry them.
        self.stored_row_ids: dict[str, str] = {}

    def _warn(self, kind, detail: object, *, step: str | None = None) -> None:
        self.finalization_warnings.append(
            FinalizationWarning(
                kind=kind,
                detail=safe_assignment_text(str(detail), limit=200) or "unknown",
                step=step,
            )
        )

    def _route_turn_write(self, outcome, *, step: str):
        """Account for a turn-journal transition. No write is lost silently."""

        if outcome is not MissionChatTurnPersistOutcome.PERSISTED:
            self._warn(
                FinalizationWarningKind.TURN_RECORD_NOT_PERSISTED,
                getattr(outcome, "value", None) or "no_outcome",
                step=step,
            )
        return outcome

    def _stamp_finalization(self, data: dict) -> dict:
        if self.finalization_warnings:
            data["finalization_warnings"] = [
                warning.as_dict() for warning in self.finalization_warnings
            ]
        return data

    def _queue_leftover_steer(self, *, turn_returned: bool = True) -> None:
        """Input the turn finished before absorbing becomes the root's next turn (never dropped).

        ``turn_returned`` False is the raised turn: no result hands anything back, so every
        steer it accepted and never stored is re-delivered from the watcher's ledger.
        """

        from .leftover_steer import queue_leftover_steer, requeue_undelivered_steers

        raw = getattr(getattr(self, "chat_result", None), "raw", None) if turn_returned else None
        try:
            queue_leftover_steer(
                self.args, session_id=self.session_id,
                client_message_id=self.client_message_id, raw=raw, origin=self.turn_record.origin,
            )
            requeue_undelivered_steers(
                self.args, session_id=self.session_id, client_message_id=self.client_message_id,
                session_db=self.session_db, turn_returned=turn_returned, raw=raw,
                origin=self.turn_record.origin,
            )
        except Exception as exc:
            self._warn(FinalizationWarningKind.LEFTOVER_STEER_NOT_QUEUED, type(exc).__name__)

    def commit(self) -> int:
        """Run the phases in ledger order; the first exit code a phase returns ends the turn."""

        code = self._bind_instance()
        if code is None:
            code = self._answer_prior_attempt()
        if code is None:
            code = self._admit_retry()
        if code is None:
            code = self._admit_run_workdir()
        if code is not None:
            return code
        self._build_context()
        self._observe()
        self._open_stream()
        try:
            self._write_ahead()
            self._run_model()
            self._fold_profile_timing()
            self._attach_turn_results()
        except Exception as exc:
            code = self._settle_failure(exc)
            self._queue_leftover_steer(turn_returned=False)
            return code
        if self._run_was_stopped():
            # A stop is not a reply: its own settle (``stopped``), never the native commit.
            try:
                return self._settle_stopped()
            except Exception as exc:
                return self._settle_failure(exc)
        self._commit_native()
        self._queue_leftover_steer()
        # The native reply is durable. Projection/bookkeeping failures deliberately
        # leave `native_committed` intact so an idempotent retry can repair the
        # projection without ever invoking the provider again.
        try:
            return self._project()
        except Exception as exc:
            return self._projection_failed(exc)


def _mission_chat_commit_turn(plan, deferred, presence) -> int:
    """The SOLE writer for a mission-chat turn. Runs under the chat-root lease.

    Every durable write from ``open_chat`` onward lives in ``TurnCommit``, so
    the lease that serialises a chat root actually covers them — before the
    plan/commit split the first three ran outside it, twice, on the way to
    acquiring it.

    ``deferred`` is the one value that flows back OUT: a
    ``MissionChatDeferredFinalization`` the caller runs after the ``with`` block
    exits. Nothing that writes the root's turn or transcript state may go in it;
    it exists for post-emit decoration whose only cost is time — today, the
    auxiliary-LLM auto-title and the metadata event that reports a title change.

    ``presence`` is a ``ChatTurnPresence`` the caller owns (C1h-bis). The turn
    publishes its START on it, one line after the write-ahead journal record
    that puts the turn in the ``running_work`` projection; the caller publishes
    the END from its ``finally``, because a turn has fourteen terminal
    transitions and no single exit.
    """

    return TurnCommit(plan, deferred, presence).commit()
