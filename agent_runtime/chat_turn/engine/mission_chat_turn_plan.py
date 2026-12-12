"""Everything a mission-chat turn resolved before it started writing: the plan/commit boundary.

Holds :class:`MissionChatTurnPlan`.
"""

from __future__ import annotations

from dataclasses import dataclass

__layer__ = "models"
__all__ = ["MissionChatTurnPlan"]

@dataclass(frozen=True, slots=True)
class MissionChatTurnPlan:
    """Everything a mission-chat turn RESOLVED before it started writing.

    ``_cmd_mission_chat_message`` used to be one 1,600-line body that re-entered
    ITSELF once to take the chat-root lease
    (``return _cmd_mission_chat_message(args)`` inside ``with lease:``). That
    re-entry is why five durable writes ran TWICE per turn — the instance
    derive, the mint, ``open_chat``, the session ensure, and the model-override
    persist all happened before the lease and then again inside it — and why the
    turn's phase state had to be smuggled across the boundary on ``args._*``
    attributes, because a second pass would otherwise rediscover "the caller
    named a session" and report every freshly minted dispatch thread as a plain
    continuation.

    This object is that boundary made explicit: the plan phase resolves it once,
    and the commit phase runs ONCE, under the lease, from these fields. It is
    frozen because a plan that could be mutated after the lease was taken would
    reintroduce exactly the ambiguity the ``args._*`` attributes encoded.

    Deliberately NOT yet true of the plan phase, and stated rather than implied:
    it is not pure. Two durable writes still precede it — the instance
    derive-from-workers that target resolution reads, and the mint that MAKES
    the ``session_id`` this lease is keyed on (there is nothing to lock before a
    thread exists). Retiring those two, and replacing the remaining
    ``getattr(args, ...)`` reads with a request object, is the rest of the
    proposal.

    Fields are typed ``object`` on purpose: they carry CLI argparse namespaces
    and store handles from ``hermes_cli``, which ``agent_runtime`` must not
    import (the dependency runs the other way).
    """

    args: object
    cfg: object
    session_db: object
    instance_store: object
    persona: object
    normalized_persona: str
    persona_instance_id: object
    display_name: str
    session_id: str
    client_message_id: str
    session_established: object
    clarify_binding: object
    stated_session_id: object
    requested_by_session: str
    turn_relay_chain: object
    relay_chain_in: object
    relay_deadline: object
    #: The turn's monotonic timeline (``mission_chat_phases.TurnPhaseMarks``),
    #: anchored at command-handler ENTRY — before the plan phase resolves
    #: anything — because "how long did admission take?" must include the
    #: resolution work, not start after it. That is the whole of gap G1.
    #:
    #: It is a MUTABLE object on a frozen plan, and that is deliberate rather
    #: than an exception being smuggled: the plan is frozen so no phase
    #: DECISION can change after the lease is taken, and a clock records
    #: nothing the turn reads back. Nothing downstream may branch on a mark.
    phases: object

    #: chat-turn-prep Stage 4: milliseconds the PLAN phase spent opening the
    #: chat ``SessionDB``, or ``None`` when it was not measured.
    #:
    #: Carried here for the same reason ``phases`` is: the cost is paid in
    #: ``_cmd_mission_chat_message``, before the lease and before any runner
    #: exists, and it is READ in ``_mission_chat_commit_turn`` — a different
    #: function. The plan IS the boundary between those two, and smuggling the
    #: value across on an ``args._*`` attribute instead is exactly the pattern
    #: this object exists to retire.
    #:
    #: Unlike ``phases`` this is an immutable ``int | None``: a measurement taken
    #: once, not an instrument that keeps recording. ``None`` means UNMEASURED
    #: and must reach the record as an absent key, never a zero. Defaulted so a
    #: caller that could not measure is not forced to invent a value.
    session_db_open_ms: object = None

    #: chat-turn-prep CP-7: the near end of the chat-lane bundle's
    #: moved-key-component window, sampled at the ANCHOR, or ``None`` when the
    #: bundle module could not be consulted.
    #:
    #: Carried here for exactly the reason ``session_db_open_ms`` is: the cursor
    #: has to be taken in ``_cmd_mission_chat_message`` before the turn does any
    #: work, and the names it opens are read in ``_mission_chat_commit_turn``,
    #: which is a different function. The list it indexes into is thread-local
    #: and cumulative (``chat_lane_bundle.key_material_moves_this_thread``) — a
    #: counter this lane RESET would let two overlapping turns on one pooled
    #: serve thread destroy each other's measurement, which is the rule
    #: ``registry_probe_rounds`` and ``visibility_bundle_builds`` already follow.
    #:
    #: ``None`` means the window was never opened, and the turn then names no
    #: component rather than inheriting the previous turn's.
    bundle_key_material_cursor: object = None
