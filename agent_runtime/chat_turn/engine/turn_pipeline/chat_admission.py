"""Answers a send that lost the chat-root lease: duplicate in flight, idempotent replay, may-have-run, queued or busy.

Separate because it decides, reading only, what a send that found its root held gets back (replay, defer,
refuse) before anything runs; the run itself is ``chat_turn_commit``, the turn's setup ``chat_turn_setup``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from types import MappingProxyType
from typing import Any, Callable, Final, Mapping

from agent_runtime.chat_turn.engine.chat_observation_policy import BUSY_RETRY_AFTER_MS, chat_observation_guidance
from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind, ExecutionState
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
from agent_runtime.chat_turn.engine.chat_turn_reservations import ChatTurnReservationError
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    TURN_STATE_EXECUTING,
    TURN_STATE_INTERRUPTED,
    TURN_STATE_NATIVE_COMMITTED,
    TURN_STATE_PENDING,
    TURN_STATE_PROJECTED,
)
from agent_runtime.chat_turn.engine.message_admission import refuse_rerun
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.chat_turn.engine.persona_chat_events import (
    mission_chat_emit,
    publish_persona_chat_send_refused_event,
)
from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text
from .chat_history_writes import (
    _persona_chat_existing_turn,
)
from .chat_reply_stamps import _stamp_reply_media, _stamp_turn_visibility
from .chat_send_queue import _busy_root_queues, _mission_chat_enqueue_busy

__layer__ = "lanes"
__all__ = [
    "_may_have_run_payload",
    "_mission_chat_busy_outcome",
]


#: The journal states that mean "the root's CURRENT turn is this very
#: ``client_message_id``". Narrower than ``INFLIGHT_TURN_STATES`` on purpose:
#: ``running`` is the legacy pre-journal spelling no live transition produces.
_DUPLICATE_IN_FLIGHT_TURN_STATES = frozenset(
    {TURN_STATE_PENDING, TURN_STATE_EXECUTING}
)


class BusyOutcome(Enum):
    """Whose turn a busy chat root is running, as far as the journal can prove it."""

    # ``auto()``, not strings: the member is a decision, never a wire value, so
    # it must not shadow the journal-state spellings it classifies (W0-G5).
    DUPLICATE_IN_FLIGHT = auto()
    REPLAY = auto()
    BUSY = auto()


#: A journal state class -> the outcome it proves. Read in this order and the
#: first match wins. A state in neither (no record, an unreadable one, a settled
#: state with nothing to serve) is ``BUSY`` — after the one never-re-run rule
#: has had its say (``_busy_may_have_run``). ``interrupted`` replays when
#: SessionDB holds its reply.
_BUSY_STATE_CLASSES: Final[tuple[tuple[BusyOutcome, frozenset[str]], ...]] = (
    (BusyOutcome.DUPLICATE_IN_FLIGHT, _DUPLICATE_IN_FLIGHT_TURN_STATES),
    (BusyOutcome.REPLAY, frozenset({TURN_STATE_PROJECTED, TURN_STATE_NATIVE_COMMITTED, TURN_STATE_INTERRUPTED})),
)


def _busy_outcome_for(journal_state: str | None) -> BusyOutcome:
    return next(
        (outcome for outcome, states in _BUSY_STATE_CLASSES if journal_state in states),
        BusyOutcome.BUSY,
    )


@dataclass(frozen=True)
class _BusySend:
    """A send that lost the chat-root lease, and what the journal says about its id."""

    args: Any
    session_db: Any
    session_id: str
    client_message_id: str
    normalized_persona: str
    persona_instance_id: Any
    session_established: Any
    exc: Any
    journal: dict
    journal_state: str | None
    turn_id: Any


def _busy_duplicate_in_flight(send: _BusySend) -> int:
    data = {
        "ok": False,
        "capability_id": "mission.chat.message",
        "execution_state": ExecutionState.BLOCKED,
        "error_kind": ChatErrorKind.CHAT_TURN_DUPLICATE_IN_FLIGHT,
        "duplicate_in_flight": True,
        **chat_observation_guidance(),
        # Explicitly NOT busy. A consumer that switches on this flag must
        # not see a duplicate-in-flight as a lost message.
        "chat_busy": False,
        "journal_state": send.journal_state,
        "root_chat_session_id": send.session_id,
        "session_id": send.session_id,
        "client_message_id": send.client_message_id,
        "turn_id": send.turn_id,
        "lease_owner": send.exc.owner,
        "error": (
            "this client_message_id is the turn currently running on this root"
        ),
        "next_expected": (
            "do not resend a new id and do not resolve; re-present this same "
            "client_message_id after the turn settles to replay its committed reply"
        ),
    }
    publish_persona_chat_send_refused_event(
        session_id=send.session_id,
        client_message_id=send.client_message_id,
        persona_id=send.normalized_persona,
        persona_instance_id=send.persona_instance_id,
        error_kind=ChatErrorKind.CHAT_TURN_DUPLICATE_IN_FLIGHT,
        lease_owner=send.exc.owner,
    )
    mission_chat_emit(send.args, data)
    return 2


def _may_have_run_payload(*, session_id: str, client_message_id: str, turn_id: Any, journal_state: str | None,
                          refusal: ChatTurnReservationError) -> dict[str, Any]:
    """The refusal of an id whose turn may already have run: what is known, and that a new id is the way on.

    Every lane's answer to ``refuse_rerun`` (the leased prior-attempt answer and the busy root alike), so
    the wording and the facts cannot drift apart between them.
    """

    facts = refusal.data
    error = ("this turn may already have run: its model call was submitted and no reply was recorded, "
             "so this client_message_id never runs again")
    next_expected = "send again with a new client_message_id"
    last_tool = facts.get("last_tool")
    if last_tool:
        # Name where the dead executor stopped, so the operator's next step is about THAT tool.
        outcome = last_tool.get("status") or "no recorded outcome"
        if last_tool.get("exit_code") is not None:
            outcome += f", exit {last_tool['exit_code']}"
        error += f"; the last tool it started was '{last_tool.get('name')}' ({outcome})"
        unfinished = ", since it may not have finished" if last_tool.get("status") == "started" else ""
        next_expected = f"check what '{last_tool.get('name')}' left behind{unfinished}, then {next_expected}"
    return {
        "ok": False,
        "capability_id": "mission.chat.message",
        "execution_state": ExecutionState.BLOCKED,
        "error_kind": ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN,
        "journal_state": journal_state,
        "root_chat_session_id": session_id,
        "session_id": session_id,
        "client_message_id": client_message_id,
        "turn_id": turn_id,
        **facts,
        "error": error,
        "next_expected": next_expected,
    }


def _busy_may_have_run(send: _BusySend) -> int | None:
    """The one never-re-run rule on a busy root: refuse now, never queue a send that would be refused when run."""

    try:
        refuse_rerun(send.journal)
    except ChatTurnReservationError as refusal:
        mission_chat_emit(send.args, _may_have_run_payload(
            session_id=send.session_id, client_message_id=send.client_message_id, turn_id=send.turn_id,
            journal_state=send.journal_state, refusal=refusal))
        return 2
    return None


def _busy_replay(send: _BusySend) -> int | None:
    """The idempotent replay, served read-only; ``None`` when there is no reply to serve."""

    stored_reply = send.journal.get("stored_reply")
    if stored_reply is None:
        replay = _persona_chat_existing_turn(
            session_db=send.session_db,
            session_id=send.session_id,
            client_message_id=send.client_message_id,
        )
        assistant = replay.get("assistant")
        if isinstance(assistant, dict):
            stored_reply = assistant.get("content")
    if stored_reply is None:
        return None
    reply_text = redact_persona_chat_text(
        stored_reply
    )
    data = {
        "ok": True,
        "capability_id": "mission.chat.message",
        "persona_id": send.normalized_persona,
        "persona_instance_id": send.persona_instance_id,
        "root_chat_session_id": send.session_id,
        "active_session_id": send.journal.get("active_session_id") or send.session_id,
        "session_id": send.session_id,
        "chat_session_id": send.session_id,
        # A replay reports the same thread lineage the original turn
        # did — see the leased replay branch in the commit phase.
        "session_established": send.session_established,
        "client_message_id": send.client_message_id,
        "turn_id": send.turn_id,
        "execution_state": ExecutionState.COMPLETED,
        "reply": reply_text,
        "idempotent_replay": True,
        "journal_state": send.journal_state,
        # ``native_committed`` still owes the settling→projected walk.
        # It is deliberately NOT done here (it is a journal WRITE); the
        # next lease-holding presentation of this id finishes it.
        "next_expected": (
            "duplicate client message id replayed from the turn journal "
            "while another turn holds this chat root"
        ),
    }
    _stamp_turn_visibility(data, reply_text)
    _stamp_reply_media(data, reply_text, send.args)
    mission_chat_emit(
        send.args, data, f"mission chat reply for {send.normalized_persona}"
    )
    return 0


def _busy_refused(send: _BusySend) -> int:
    # No record, an unreadable record, or a settled state with no reply to
    # serve: the root is busy with something that is not provably this message.
    data = {
        "ok": False,
        "capability_id": "mission.chat.message",
        "execution_state": ExecutionState.REJECTED,
        "error_kind": ChatErrorKind.CHAT_BUSY,
        "chat_busy": True,
        "retry_after_ms": BUSY_RETRY_AFTER_MS,
        "root_chat_session_id": send.session_id,
        "session_id": send.session_id,
        "lease_owner": send.exc.owner,
        "client_message_id": send.client_message_id,
        "error": str(send.exc),
    }
    # Durable FIRST, then the wire. A refused send is the one turn outcome
    # that writes nothing by construction — every durable write lives inside
    # the lease this branch never acquired — so before 2026-08-09 an
    # operator message lost to a busy root left no trace anywhere: not in
    # the transcript, not in the turn journal, not in the EventLog. The
    # refusal envelope on stdout was the only evidence, and it died with the
    # banner that rendered it.
    publish_persona_chat_send_refused_event(
        session_id=send.session_id,
        client_message_id=send.client_message_id,
        persona_id=send.normalized_persona,
        persona_instance_id=send.persona_instance_id,
        error_kind=ChatErrorKind.CHAT_BUSY,
        lease_owner=send.exc.owner,
    )
    mission_chat_emit(send.args, data)
    return 2


def _busy_other_turn(send: _BusySend) -> int:
    # Somebody else's turn holds the root. An operator send is accepted and
    # queued behind it (owner ruling 2026-10-10, ``chat_send_queue``); an agent
    # relay or a delivery forge keeps ``chat_busy`` and retries from its own queue.
    if _busy_root_queues(send.args):
        return _mission_chat_enqueue_busy(
            send.args,
            session_id=send.session_id,
            client_message_id=send.client_message_id,
        )
    return _busy_refused(send)


#: The outcome -> its answer. A ``None`` from an answer (a replay with nothing
#: to replay) falls through to ``BUSY``'s.
_BUSY_OUTCOMES: Final[Mapping[BusyOutcome, Callable[[_BusySend], int | None]]] = MappingProxyType(
    {
        BusyOutcome.DUPLICATE_IN_FLIGHT: _busy_duplicate_in_flight,
        BusyOutcome.REPLAY: _busy_replay,
        BusyOutcome.BUSY: _busy_other_turn,
    }
)


def _mission_chat_busy_outcome(
    *,
    args,
    session_db,
    session_id: str,
    client_message_id: str,
    normalized_persona: str,
    persona_instance_id,
    session_established,
    exc,
) -> int:
    """Answer a send that lost the chat-root lease. Emits, returns the exit code.

    **Reads only.** Every branch here runs OUTSIDE the lease it just failed to
    acquire, against a root another turn is actively writing, so it may not
    transition the journal, may not publish the projection event (that helper
    writes a ``projection_event_emitted`` marker through
    ``transition_mission_chat_turn``), and may not touch SessionDB. The turn
    journal is per-session JSON on disk and readable without the lease; that
    read is the whole mechanism.

    Why this exists (2026-08-24 incident). ``_cmd_mission_chat_message`` splits
    plan → commit, and ALL of the lane's dedupe/idempotent-replay logic lives
    inside ``_mission_chat_commit_turn`` — i.e. AFTER the lease. So a duplicate
    of the turn that is CURRENTLY RUNNING died ``chat_busy`` before any dedupe
    could see it. ``chat_busy`` means "someone else holds the root", which a
    caller is entitled to read as "your message never landed": the Launcher's
    streaming-inactivity fallback re-presented its own still-running
    ``client_message_id``, got ``chat_busy``, and painted a delivered turn as a
    rejection while the agent's reply committed 20 seconds later.

    The distinction this restores is: *whose* turn is the busy root running?

    * this message's, still going  → ``chat_turn_duplicate_in_flight`` (BLOCKED,
      non-terminal: do not resend a new id, do not resolve, re-present THIS id)
    * this message's, already answered → the idempotent replay, served read-only
    * this message's, may have run → ``chat_turn_may_have_run`` (``refuse_rerun``), never queued
    * somebody else's              → an operator send is queued behind it
      (``chat_send_queue``, owner ruling 2026-10-10); an agent relay or a
      delivery forge is refused ``chat_busy``, exactly as before

    A torn or missing journal read simply falls through to that last arm — the
    degraded answer, never a wrong one.
    """

    journal = (
        mission_chat_turn_record(
            session_id=session_id, client_message_id=client_message_id
        )
        or {}
    )
    journal_state = safe_assignment_token(journal.get("state"))
    send = _BusySend(
        args=args,
        session_db=session_db,
        session_id=session_id,
        client_message_id=client_message_id,
        normalized_persona=normalized_persona,
        persona_instance_id=persona_instance_id,
        session_established=session_established,
        exc=exc,
        journal=journal,
        journal_state=journal_state,
        turn_id=journal.get("turn_id") or client_message_id,
    )
    outcome = _busy_outcome_for(journal_state)
    code = None if outcome is BusyOutcome.BUSY else _BUSY_OUTCOMES[outcome](send)
    if code is None:
        code = _busy_may_have_run(send)
    return _BUSY_OUTCOMES[BusyOutcome.BUSY](send) if code is None else code
