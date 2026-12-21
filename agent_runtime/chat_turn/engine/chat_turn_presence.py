"""A chat turn publishes its own START and END on the stream lane.

Stage C1h-bis of ``remote-chat-parity.md``. C1h measured the hole this module
closes, on a real serve: a turn started over ``runtime.chat.message`` has its
``running_work`` ``chat_turn`` row in the projection the instant the write-ahead
journal record lands, but **nothing published a frame on the turn's own
account**. The stream hub is event-driven — ``stream.stream_frames`` tails the
EventLog and rebuilds a core when the offset moves — and a chat turn running a
model appends nothing of its own between the write-ahead and the projection
commit. So a SECOND console holding only the ``stream`` lane (the Mac's own
launcher, while Windows prompts it) learned of a running turn late, or not until
an unrelated write moved the log; C1h's own measurement test had to issue five
real ``runtime.agent.create`` calls mid-turn before it could sample a row.

The frame is the ``running_work`` DELTA, not a new frame kind
-------------------------------------------------------------
There is no new wire vocabulary here and there deliberately is none. The
projection already carries the row (``running_work._collect_chat_turns``, off
``mission_chat_turns.inflight_turn_rows``); what was missing was a reason for
the hub to look. An EventLog append IS that reason and is the only one — the
producer's other wake-ups are its heartbeat and the Stage-12 freshness
backstop, and the backstop exists precisely to name a write that appended no
event as a producer bug. So this module appends an event and the existing
pipeline does the rest, exactly as the DISPATCH lane of the same projection
already works: ``dispatch.recorded`` when a detached dispatch starts,
``dispatch.completed`` when it settles, and the row appears and disappears on
subscribers' screens because of them.

Both doors, one place
---------------------
``runtime.chat.message`` (the method a paired console calls) lowers to argv and
is dispatched through the same argparse tree ``harness mission-chat message``
takes — see ``agent_runtime/chat_turn/engine/chat_turn.py``'s header. So the two entry points
share ONE core, ``persona_commands._cmd_mission_chat_message`` /
``_mission_chat_commit_turn``, and the publish belongs there rather than in the
method shim: a shim-side publish would leave every locally-typed turn (the lane
the local launcher still uses) unpublished.

Fail-safe, and never a turn's problem
-------------------------------------
A notification is not the turn. Every append here is wrapped: a full event log,
an unwritable store or a contract rejection returns ``False`` and the turn
proceeds untouched. The precedent is ``publish_persona_chat_projection_event``
one lane over, whose comment states the same rule for the same reason — the
reply is already durable; a missed notification must not cost it.

END is published exactly once, and only if START was
----------------------------------------------------
:meth:`ChatTurnPresence.publish_ended` is a no-op unless :meth:`publish_started`
actually appended. That keeps the pairing honest on the paths that never reach
the write-ahead at all — a busy chat root, a refused send, a missing message —
where an unpaired "the turn ended" would announce a turn that never began. It
is also idempotent: the caller runs it from a ``finally``, and a second call
after a normal one publishes nothing.

The END event's ``state`` is READ from the journal at publish time rather than
passed in. The commit function has fourteen terminal transitions and a caller
that sees only an exit code; asking the store what state the record is actually
in is the one answer that cannot drift from what the projection will report,
which is the whole point of publishing at all. A record that has been garbage
collected answers ``"absent"`` — also a fact, and the one a consumer needs (the
row is gone).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from contextvars import Context, ContextVar, copy_context
from typing import Any

__layer__ = "stores"

from agent_runtime.providers import ModelRoute

logger = logging.getLogger(__name__)

__all__ = [
    "EVENT_TURN_ENDED",
    "EVENT_TURN_MODEL_ROUTE_CHANGED",
    "EVENT_TURN_STARTED",
    "ChatTurnPresence",
]

#: Registered in :mod:`agent_runtime.vocabulary.event_contracts` in the same
#: commit as this emitter, per S55.
EVENT_TURN_STARTED = "persona_chat.turn_started"
EVENT_TURN_ENDED = "persona_chat.turn_ended"
EVENT_TURN_MODEL_ROUTE_CHANGED = "persona_chat.turn_model_route_changed"

#: What :meth:`ChatTurnPresence.publish_ended` reports when the turn journal has
#: no record for the turn any more. Not ``"unknown"``: the store answered, and
#: "the record is gone" is a different fact from "the state could not be read".
STATE_ABSENT = "absent"

#: The terminal payload's fields the END row carries, as the turn's settle reads them (``chat_turn_settles``).
ENDING_FIELDS = ("refusal_class", "fix_hint", "summary", "provider_refusal", "person_row_id", "reply_row_id")
#: The terminal payload of the turn whose presence is capturing in this context (:meth:`ChatTurnPresence.capture`).
_TERMINAL: ContextVar[list[dict[str, Any]] | None] = ContextVar("chat_turn_presence_terminal", default=None)


def note_terminal_payload(data: Any) -> None:
    """Hand the turn's terminal payload to the capturing presence; no-op when none is capturing."""

    box = _TERMINAL.get()
    if box is not None and isinstance(data, dict):
        box[:] = [dict(data)]


def _instance_may_have_changed(persona_instance_id: str) -> None:
    """A turn's start or end may move its agent's working state (``persona_instance_changes``)."""

    if persona_instance_id:
        from agent_runtime.agents import instance_may_have_changed

        instance_may_have_changed(persona_instance_id)


class ChatTurnPresence:
    """One turn's two stream publishes. Built per turn, used from two places.

    Constructed by the chat-turn core's caller so the END publish can live in
    its ``finally`` — the only place on that function that every exit passes
    through — while the START publish stays where it belongs, immediately after
    the write-ahead journal record that makes the row real.
    """

    __slots__ = ("_ended", "_identity", "_journal_context", "_running", "_started", "_terminal")

    def __init__(self) -> None:
        self._identity: dict[str, Any] | None = None
        self._journal_context: Context | None = None
        self._started = False
        self._ended = False
        #: The root this turn holds running in ``chats.chat_turn_started``, until the END call frees it.
        self._running: str | None = None
        #: The turn's terminal payload (:func:`note_terminal_payload`), read by the END publish.
        self._terminal: list[dict[str, Any]] = []

    @contextlib.contextmanager
    def capture(self) -> Iterator[None]:
        """Collect the terminal payload of the turn run in this context, for the END row."""

        token = _TERMINAL.set(self._terminal)
        try:
            yield
        finally:
            _TERMINAL.reset(token)

    @property
    def started(self) -> bool:
        """Whether a START frame was published for this turn."""

        return self._started

    def publish_started(
        self,
        *,
        session_id: str,
        client_message_id: str,
        turn_id: str,
        persona_id: str,
        persona_instance_id: str,
        active_session_id: str | None = None,
    ) -> bool:
        """Announce a turn that is now in the projection. Returns whether it landed.

        Call AFTER the write-ahead journal transition persisted, never before:
        the frame the hub builds from this event is a fresh projection, and a
        projection taken before the record exists carries no row — which is the
        "published too early" shape that reads exactly like "never published".
        """

        if self._started:
            return False
        identity = {
            "persona_instance_id": str(persona_instance_id or ""),
            "root_chat_session_id": str(session_id or ""),
            "client_message_id": str(client_message_id or ""),
            "turn_id": str(turn_id or client_message_id or ""),
            "active_session_id": str(active_session_id or session_id or ""),
        }
        self._identity = dict(identity, persona_id=str(persona_id or ""))
        # The chat runs from here, whether or not the START append lands (a failed one is retried at
        # the provider boundary); the chat lists read it as ``busy``. Once per turn.
        if self._running is None and identity["root_chat_session_id"]:
            from agent_runtime.chats import chat_turn_started

            self._running = identity["root_chat_session_id"]
            chat_turn_started(self._running, identity["persona_instance_id"] or None)
        if not self._append(EVENT_TURN_STARTED, identity):
            return False
        self._journal_context = copy_context()
        self._started = True
        _instance_may_have_changed(identity["persona_instance_id"])
        return True

    def publish_model_route(self, route: ModelRoute) -> bool:
        """Notify Running Work after the executing turn's route is readable from the journal."""
        if self._journal_context is None or self._ended:
            return False
        # The provider runs in a profile context. Write to the same journal that registered the turn.
        return self._journal_context.copy().run(self._publish_model_route, route)

    def _publish_model_route(self, route: ModelRoute) -> bool:
        from agent_runtime.chat_turn.engine.mission_chat_turns.journal import record_active_model_route

        identity = self._identity
        if identity is None or not record_active_model_route(
            session_id=identity["root_chat_session_id"], client_message_id=identity["client_message_id"],
            turn_id=identity["turn_id"], route=route,
        ):
            return False
        return self._append(
            EVENT_TURN_MODEL_ROUTE_CHANGED,
            {key: value for key, value in identity.items() if key != "persona_id"},
        )

    def publish_ended(self) -> bool:
        """Announce that the turn left the in-flight set. Returns whether it landed.

        A no-op unless :meth:`publish_started` published, and a no-op on every
        call after the first.
        """

        running, self._running = self._running, None
        if running is not None:
            from agent_runtime.chats import chat_turn_ended

            # MUTATION: skip this call and test_a_running_turn_reads_busy_on_both_chat_lists reads busy after the turn.
            chat_turn_ended(running, str((self._identity or {}).get("persona_instance_id") or "") or None)
        if not self._started or self._ended or self._identity is None:
            return False
        self._ended = True
        self._journal_context = None
        identity = {
            key: value
            for key, value in self._identity.items()
            if key != "persona_id"
        }
        landed = self._append(
            EVENT_TURN_ENDED,
            dict(identity, state=self._journal_state(), **self._ending()),
        )
        _instance_may_have_changed(identity["persona_instance_id"])
        return landed

    # -- internals ---------------------------------------------------------

    def _ending(self) -> dict[str, Any]:
        """The turn's refusal, hint, summary and row ids, read from its terminal payload as its settle reads them."""

        if not self._terminal:
            return {}
        from agent_runtime.chat_turn.engine.chat_turn_settles import outcome_from_payload

        outcome = outcome_from_payload(self._terminal[-1])
        return {key: value for key in ENDING_FIELDS if (value := getattr(outcome, key)) is not None}

    def _journal_state(self) -> str:
        """The journal's own word for where this turn ended up."""

        identity = self._identity or {}
        try:
            from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record

            record = mission_chat_turn_record(
                session_id=identity.get("root_chat_session_id", ""),
                client_message_id=identity.get("client_message_id", ""),
            )
        except Exception:
            return STATE_ABSENT
        if not isinstance(record, dict):
            return STATE_ABSENT
        return str(record.get("state") or "") or STATE_ABSENT

    def _append(self, event_type: str, payload: dict[str, Any]) -> bool:
        """One bounded, fail-safe EventLog append."""

        identity = self._identity or {}
        try:
            from hermes_time import now

            from agent_runtime.store import EventLog
            from agent_runtime.vocabulary import Event

            EventLog().append(
                Event(
                    type=event_type,
                    # Chat is the only lane (contract 45): a chat turn has no
                    # task binding to report, so these are constants rather
                    # than values that could only ever be None.
                    task_id=None,
                    run_id=None,
                    persona_id=str(identity.get("persona_id") or "") or None,
                    ts=now(),
                    payload=payload,
                    session_id=payload.get("root_chat_session_id") or None,
                    turn_id=payload.get("turn_id") or None,
                )
            )
        except Exception as exc:
            # A notification is not the turn. See the module docstring. But a
            # lost publish is named, never silent: a second console that never
            # saw this turn is otherwise unexplainable after the fact.
            logger.warning(
                "chat_turn_presence.append_failed event=%s turn=%s error=%s",
                event_type,
                payload.get("turn_id") or "",
                type(exc).__name__,
            )
            return False
        return True
