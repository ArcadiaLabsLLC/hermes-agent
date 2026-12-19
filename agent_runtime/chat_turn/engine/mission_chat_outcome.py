"""Mission-chat turn OUTCOME vocabulary — ``execution_state`` / ``error_kind``.

Sibling of ``mission_chat_turns``, which owns the turn LIFECYCLE states
(``pending`` -> ``executing`` -> ...). This module owns the two fields the CLI
puts on the *wire* to describe how a turn ENDED:

* ``execution_state`` — the coarse outcome class a caller switches on.
* ``error_kind``      — the typed reason a non-``completed`` outcome carries.

It also holds the named failure outcomes those two fields are spelled in (:class:`TurnOutcome`, the failure table,
``PROVIDER_REFUSED_OUTCOME`` / ``PROVIDER_UNAVAILABLE_OUTCOME`` / ``REQUEST_UNSENT_OUTCOME``) and the import-time
guard over all of it. The provider's verdict is ``provider_refusal_verdict``; naming a failed turn is
``turn_failure_classification``; the plan/commit boundary is ``mission_chat_turn_plan``; the post-lease tail and its
warnings are ``mission_chat_finalization``.

Why it exists
-------------
Both fields were spelled as bare string literals inside
``hermes_cli/harness_parts/persona_commands.py``: 26 ``"execution_state"``
sites across 7 values, 35 ``"error_kind"`` sites across 16 literal values plus
4 dynamic ones. That file was ``exec``'d into ``harness.py``'s globals rather
than imported (until lane H1; lane H3 split it into ``harness_parts/persona/``),
so nothing could import the vocabulary to check it, and 16
read-only Launcher consumers depend on the exact spellings. A typo was a silent
wire break: the Launcher would simply not match, and no test in either repo
would notice.

This is the same finding ``mission_chat_turns`` recorded for the turn states —
"a consumer was free to invent a spelling" — one field over. The house remedy
is the same: ONE table, structural import-time guards that raise (never
``assert``, so ``python -O`` cannot strip the contract), and every consumer
asks the table instead of re-spelling it.

Wire compatibility
------------------
Every member's VALUE is byte-identical to the literal it replaced. ``StrEnum``
members ARE ``str``, so ``json.dumps`` emits the same bytes, ``==`` against a
plain string still holds, and no call site needed a ``.value``. Adding a value
here is a WIRE CHANGE and must be treated as one.

Not owned here
--------------
Three sibling decision modules already type their own ``error_kind`` and hand
it to this lane through a decision object (``relay_policy.RelayDecision``,
``target_policy.TargetDecision``, ``PersonaChatMintError.code``). Re-spelling
their values here would create exactly the second authority this module exists
to retire, so they are declared in ``DELEGATED_ERROR_KIND_SOURCES`` for the
record and stay typed at their source.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from agent_runtime.chat_turn.engine.provider_refusal_verdict import ProviderRefusal

__layer__ = "models"

__all__ = [
    "DELEGATED_ERROR_KIND_SOURCES",
    "FAILURE_EXECUTION_STATES",
    "MISSION_CHAT_EXIT_FAILURE",
    "MISSION_CHAT_EXIT_OK",
    "OK_EXECUTION_STATES",
    "PROVIDER_REFUSED_OUTCOME",
    "PROVIDER_UNAVAILABLE_OUTCOME",
    "ChatErrorKind",
    "RetryAdvice",
    "ExecutionState",
    "TurnOutcome",
    "retry_advice",
    "retry_fields",
    "stamp_retry_answer",
]


# ---------------------------------------------------------------------------
# execution_state
# ---------------------------------------------------------------------------
class ExecutionState(StrEnum):
    """How a mission-chat capability call ended.

    ``budget_exhausted`` is deliberately reachable from BOTH sides of ``ok``:
    a turn that ran out of wall clock and produced nothing is a failure, and a
    turn that checkpointed with a real committed reply is a SUCCESS with a
    truncated scope. The state names the bound that was hit, not the verdict —
    ``ok`` names the verdict.
    """

    #: A refusal that never entered the write lane (retired target pre-flight).
    REFUSED = "refused"
    #: The request itself was inadmissible (bad persona, foreign root, relay).
    REJECTED = "rejected"
    #: Harness-side failure before or around the provider boundary.
    FAILED = "failed"
    #: The provider was reached but its outcome cannot be proven / progressed.
    BLOCKED = "blocked"
    #: A declared budget ended the turn. See the class docstring.
    BUDGET_EXHAUSTED = "budget_exhausted"
    #: The turn ran and settled.
    COMPLETED = "completed"
    #: The turn was stopped on purpose before it finished (an operator Stop reached the
    #: agent's interrupt seam). ``ok`` stays true — the stop worked — and the frame carries
    #: ``stopped: true`` with whatever partial reply was already written
    #: (RT-STOPPED-TURN-SETTLES-AS-A-REPLY).
    STOPPED = "stopped"
    #: The message was accepted while its chat root was busy and is queued to run
    #: after the current turn (``chat_root_send_queue``, owner ruling
    #: 2026-10-10). A success: nothing was refused, and the turn's own settle is
    #: pushed when it runs. Not the retired ``QUEUED`` (S70 tombstone): that was
    #: the free-floating assignment queue, a different lane with no consumer.
    ACCEPTED = "accepted"
    # S70 removed ``QUEUED``: its only emitter was the free-floating assignment
    # queue envelope, retired with that lane (a queued row had no consumer
    # since the 2026-07-30 chat-only purge removed ticking).


#: Exactly one of these two buckets holds every state. The partition is the
#: import-time guard's subject: a state added to the enum and to neither set
#: raises at import rather than becoming an unclassified outcome nobody
#: switched on (the exact shape of the 2026-07-26 wall-budget spinner).
OK_EXECUTION_STATES = frozenset(
    {
        ExecutionState.COMPLETED,
        ExecutionState.ACCEPTED,
        ExecutionState.STOPPED,
    }
)
FAILURE_EXECUTION_STATES = frozenset(
    {
        ExecutionState.REFUSED,
        ExecutionState.REJECTED,
        ExecutionState.FAILED,
        ExecutionState.BLOCKED,
    }
)
#: The dual-verdict state, held out of both buckets on purpose (see above).
#: ``ok`` — not the state — decides the exit code on this one.
DUAL_VERDICT_EXECUTION_STATES = frozenset({ExecutionState.BUDGET_EXHAUSTED})

#: The mission-chat lane's process exit codes. It does NOT participate in
#: ``hermes_cli.harness.ERROR_EXIT_CODES`` (the stage42 *error envelope*
#: taxonomy, whose keys are error CODES like ``not_found`` / ``invalid_payload``
#: and which this lane never consults): every mission-chat command returns 0 on
#: an ``ok`` envelope and 2 on a refusal, at every one of its ~25 returns.
MISSION_CHAT_EXIT_OK = 0
MISSION_CHAT_EXIT_FAILURE = 2


# ---------------------------------------------------------------------------
# error_kind
# ---------------------------------------------------------------------------
class ChatErrorKind(StrEnum):
    """The typed reason a mission-chat envelope is not ``ok``.

    Grouped by FAMILY below; every member belongs to exactly one family and the
    import-time guard proves it, so a new kind cannot be added without deciding
    what it is."""

    # -- request admission ---------------------------------------------------
    INVALID_REQUEST = "invalid_request"
    UNSUPPORTED_PERSONA = "unsupported_persona"
    PERSONA_INSTANCE_NOT_FOUND = "persona_instance_not_found"
    PERSONA_INSTANCE_MISMATCH = "persona_instance_mismatch"
    RETIRED_PERSONA_INSTANCE = "retired_persona_instance"
    INVALID_CHAT_MODEL_OVERRIDE = "invalid_chat_model_override"
    #: D2.04: ``retry_of`` names no interrupted / budget-exhausted turn of THIS
    #: root (absent, another state, or the send itself). A retry of a completed
    #: turn is "regenerate", out of scope; the client falls back to a plain send.
    CHAT_TURN_RETRY_TARGET_INVALID = "chat_turn_retry_target_invalid"
    #: A pasted image reference names no stored PNG/JPEG (``agent_runtime.chat_turn.engine.operator_images``).
    IMAGE_INVALID = "image_invalid"
    #: The send carries images and the model this turn runs on takes none
    #: (upstream ``decide_image_input_mode`` answered ``text``). Refused before any token.
    VISION_UNSUPPORTED = "vision_unsupported"
    #: A reviewed-file reference names no stored file (``agent_runtime.chat_turn.engine.operator_files``);
    #: the native lane's ``Refusal.FILE_INVALID`` spelling, so one client branch reads both.
    FILE_INVALID = "file_invalid"
    #: A ``retry_of`` send with no attachments of its own re-attaches the retried turn's stored
    #: images/files; one of them is no longer stored. ``safe_details.missing`` names the basenames
    #: (RT-PENDING-ATTACHMENTS-NO-READER). Refused before the write-ahead: nothing ran.
    ATTACHMENT_MISSING = "attachment_missing"
    #: A QA limit override (``--qa-*``, ``agent_runtime.chat_turn.engine.qa_turn_overrides``) sent outside a QA
    #: namespace under a QA provider pool, or out of its bounds. Refused before the write-ahead.
    QA_TURN_OVERRIDES_REFUSED = "qa_turn_overrides_refused"
    QA_TURN_OVERRIDES_INVALID = "qa_turn_overrides_invalid"

    # -- chat-root ownership / concurrency -----------------------------------
    UNKNOWN_CHAT_SESSION = "unknown_chat_session"
    FOREIGN_CHAT_SESSION = "foreign_chat_session"
    CHAT_BUSY = "chat_busy"

    # -- persistence ---------------------------------------------------------
    CHAT_SESSION_DB_UNAVAILABLE = "chat_session_db_unavailable"
    CHAT_SESSION_PERSIST_FAILED = "chat_session_persist_failed"
    CHAT_MODEL_OVERRIDE_PERSIST_FAILED = "chat_model_override_persist_failed"
    CHAT_PROJECTION_INCOMPLETE = "chat_projection_incomplete"
    # S70 removed CHAT_TRANSCRIPT_PERSIST_FAILED and POST_TURN_PERSIST_FAILED:
    # both were emitted ONLY by the retired free-floating queue/runner (the
    # mission-chat lane has its own persist kinds), and the "every owned member
    # has a producer" gate is exactly the rule that retires them with it. No
    # launcher reader existed for either string.

    # -- turn lifecycle ------------------------------------------------------
    CHAT_TURN_BUDGET_EXHAUSTED = "chat_turn_budget_exhausted"
    #: The turn's model call may already have happened and no reply was
    #: recorded: it settled ``interrupted`` with ``provider_submitted: true``, and
    #: its id never runs again (``message_admission.refuse_rerun``). Sending again
    #: means a new id. Replaced ``chat_turn_outcome_unknown`` (RPC revision 22).
    CHAT_TURN_MAY_HAVE_RUN = "chat_turn_may_have_run"
    #: The PROVIDER authored a definite "this request did not run" — a plan
    #: quota wall, a rejected credential, a model the account cannot reach.
    #: Deliberately NOT ``chat_turn_may_have_run``: there is no turn to prove
    #: either way. The 2026-09-11
    #: incident is the whole reason it exists — a Codex ``usage_limit_reached``
    #: 429 rendered as "Hermes cannot prove whether this turn completed", and
    #: the operator resent into the same wall.
    CHAT_TURN_PROVIDER_REFUSED = "chat_turn_provider_refused"
    #: The turn crossed the provider boundary but its request never left the
    #: process: no provider configured, a credential that would not resolve, a
    #: client that would not construct (D2.02). Nothing ran, so this is as
    #: KNOWN as a refusal and settles the same terminal way; it is its own kind
    #: because the remedy is setup (configure a provider), not waiting.
    CHAT_TURN_PROVIDER_UNAVAILABLE = "chat_turn_provider_unavailable"
    CHAT_TURN_NOT_SUBMITTED = "chat_turn_not_submitted"
    CHAT_TURN_RESOLUTION_MISMATCH = "chat_turn_resolution_mismatch"
    #: This exact ``client_message_id`` is the turn RUNNING on the root right
    #: now. Deliberately NOT ``chat_busy``: busy says "someone else holds the
    #: root, try again", which a caller is entitled to treat as "your message
    #: never landed". This says the opposite — the message DID land, it is being
    #: answered, and the only correct move is to re-present the SAME id later to
    #: collect the reply. The 2026-08-24 incident is the whole reason it exists:
    #: a launcher inactivity-fallback re-presented its own in-flight id, got
    #: ``chat_busy``, and painted a delivered turn as a rejection.
    CHAT_TURN_DUPLICATE_IN_FLIGHT = "chat_turn_duplicate_in_flight"


ADMISSION_ERROR_KINDS = frozenset(
    {
        ChatErrorKind.INVALID_REQUEST,
        ChatErrorKind.UNSUPPORTED_PERSONA,
        ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND,
        ChatErrorKind.PERSONA_INSTANCE_MISMATCH,
        ChatErrorKind.RETIRED_PERSONA_INSTANCE,
        ChatErrorKind.INVALID_CHAT_MODEL_OVERRIDE,
        ChatErrorKind.CHAT_TURN_RETRY_TARGET_INVALID,
        ChatErrorKind.IMAGE_INVALID,
        ChatErrorKind.VISION_UNSUPPORTED,
        ChatErrorKind.FILE_INVALID,
        ChatErrorKind.ATTACHMENT_MISSING,
        ChatErrorKind.QA_TURN_OVERRIDES_REFUSED,
        ChatErrorKind.QA_TURN_OVERRIDES_INVALID,
    }
)
CHAT_ROOT_ERROR_KINDS = frozenset(
    {
        ChatErrorKind.UNKNOWN_CHAT_SESSION,
        ChatErrorKind.FOREIGN_CHAT_SESSION,
        ChatErrorKind.CHAT_BUSY,
    }
)
PERSISTENCE_ERROR_KINDS = frozenset(
    {
        ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE,
        ChatErrorKind.CHAT_SESSION_PERSIST_FAILED,
        ChatErrorKind.CHAT_MODEL_OVERRIDE_PERSIST_FAILED,
        ChatErrorKind.CHAT_PROJECTION_INCOMPLETE,
    }
)
TURN_LIFECYCLE_ERROR_KINDS = frozenset(
    {
        ChatErrorKind.CHAT_TURN_BUDGET_EXHAUSTED,
        ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN,
        ChatErrorKind.CHAT_TURN_PROVIDER_REFUSED,
        ChatErrorKind.CHAT_TURN_PROVIDER_UNAVAILABLE,
        ChatErrorKind.CHAT_TURN_NOT_SUBMITTED,
        ChatErrorKind.CHAT_TURN_RESOLUTION_MISMATCH,
        ChatErrorKind.CHAT_TURN_DUPLICATE_IN_FLIGHT,
    }
)

_ERROR_KIND_FAMILIES = {
    "ADMISSION_ERROR_KINDS": ADMISSION_ERROR_KINDS,
    "CHAT_ROOT_ERROR_KINDS": CHAT_ROOT_ERROR_KINDS,
    "PERSISTENCE_ERROR_KINDS": PERSISTENCE_ERROR_KINDS,
    "TURN_LIFECYCLE_ERROR_KINDS": TURN_LIFECYCLE_ERROR_KINDS,
}

#: ``error_kind`` values this lane FORWARDS rather than spells. Each is already
#: a typed constant in the module that decided the refusal; recording them here
#: keeps the wire universe documented in one place without minting a second
#: authority for values another module owns.
DELEGATED_ERROR_KIND_SOURCES = {
    "agent_runtime.running_work.dispatch.relay_policy": (
        "relay_depth_limit",
        "relay_cycle",
        "relay_budget_exhausted",
    ),
    "agent_runtime.running_work.dispatch.target_policy": ("ambiguous_target", "no_instance_in_scope"),
    "agent_runtime.persona_chat_mint": ("PersonaChatMintError.code",),
    # ``--add-instance`` / ``--independent-agent`` forward an agent create/place refusal's own
    # ``data.reason`` (``agent_create.outcome.AgentCreateRefusal.reason``), the RPC lane's vocabulary.
    "agent_runtime.agents.create.agent_create": ("AgentCreateRefusal.reason",),
    # The dispatch DELIVERY QUEUE's own refusals, spoken only by
    # ``harness mission-chat dispatch redeliver``. They describe a queue row's
    # delivery state, not how a chat TURN ended, so owning them here would put
    # a second lane's vocabulary in this table — the exact duplication this
    # module exists to prevent. ``dispatch_store.REARM_ERROR_KINDS`` is the
    # authority; the verb reads it.
    "agent_runtime.running_work.dispatch.dispatch_store": (
        "dispatch_not_found",
        "dispatch_already_delivered",
        "dispatch_not_dropped",
        "dispatch_store_unavailable",
    ),
}


@dataclass(frozen=True, slots=True)
class TurnOutcome:
    """One decision: what a failed turn is called, and how the process exits."""

    execution_state: ExecutionState
    error_kind: ChatErrorKind
    exit_code: int = MISSION_CHAT_EXIT_FAILURE
    #: The provider's verdict, when the outcome IS one. Carried on the decision
    #: so the CLI lane asks ``classify_turn_failure`` once and gets both the
    #: name of the failure and the facts that justify it — rather than
    #: re-deriving the second half beside every use of the first.
    provider_refusal: ProviderRefusal | None = None


#: The whole post-provider failure decision, as a table rather than a nested
#: conditional expression. Keyed by ``(wall_budget_exceeded, provider_submitted)``.
#:
#: The 2026-07-26 incident is why the first row exists: a wall-budget death was
#: reported as "I cannot prove what the provider did", which froze BOTH ends of
#: a relay and cost an operator a full re-brief. A budget death is the opposite
#: of ambiguous — the harness knows exactly why it stopped.
_NOT_SUBMITTED = TurnOutcome(ExecutionState.FAILED, ChatErrorKind.CHAT_TURN_NOT_SUBMITTED)
_FAILURE_TABLE: dict[tuple[bool, bool], TurnOutcome] = {
    (True, True): TurnOutcome(
        ExecutionState.BUDGET_EXHAUSTED, ChatErrorKind.CHAT_TURN_BUDGET_EXHAUSTED
    ),
    (False, True): TurnOutcome(
        ExecutionState.BLOCKED, ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN
    ),
    (False, False): _NOT_SUBMITTED,
    # A wall-budget trip is only knowable AFTER the provider boundary — the budget
    # is what the runner enforces, so nothing can trip it before submission. The
    # row is unreachable by construction and stated so rather than left implicit.
    (True, False): _NOT_SUBMITTED,
}

#: The outcome a post-submission PROVIDER REFUSAL settles as. Deliberately not
#: a row in the table above: the table is keyed on two booleans, and the whole
#: finding of the 2026-09-11 incident is that a third boolean would have been
#: the third patch on one class. A refusal is a VERDICT the provider authored,
#: read off the exception, and it outranks the boolean pair — so it is looked
#: up first and the table answers everything else.
#:
#: ``FAILED``, not ``BLOCKED``: nothing is blocked. The turn is over, it never
#: ran, and there is no ambiguity for an operator to resolve.
PROVIDER_REFUSED_OUTCOME = TurnOutcome(
    ExecutionState.FAILED, ChatErrorKind.CHAT_TURN_PROVIDER_REFUSED
)

#: The outcome of a turn that crossed the boundary but whose request never
#: started (D2.02, the empty-Base-console incident). Outside the table for the
#: refusal's reason: it is PHASE evidence, a third fact the two booleans do not
#: carry, and it is asked after the provider's own verdict (a refusal is itself
#: proof the request left) and before the table. ``FAILED``: nothing ran.
PROVIDER_UNAVAILABLE_OUTCOME = TurnOutcome(
    ExecutionState.FAILED, ChatErrorKind.CHAT_TURN_PROVIDER_UNAVAILABLE
)


#: The outcome of a turn that crossed the boundary and whose hooked transport PROVED no request
#: body left (RT-PROVIDER-REQUEST-START): the not-submitted kind, as ruled. It carries the
#: hermes-authored ``provider_unavailable`` refusal block (status 0) so the journal settles it
#: terminal (``provider_refused``: nothing ran, no turn-resolve, resend unblocked) exactly as
#: D2.02's never-started turn does; ``chat_turn_may_have_run`` would forbid ever re-running a
#: request that provably never left.
REQUEST_UNSENT_OUTCOME = TurnOutcome(ExecutionState.FAILED, ChatErrorKind.CHAT_TURN_NOT_SUBMITTED)


# ---------------------------------------------------------------------------
# retry: what sending again can do after a failed turn
# ---------------------------------------------------------------------------
#
# Every exit a chat-turn failure leaves Hermes by stamps ``retry_fields`` on it: the turn's terminal payload
# (``persona_chat_events.mission_chat_emit``), the acceptance refusal (``chat_turn.ChatTurnRefusal``) and the
# ``turn_settled`` frame (``chat_turn_settles.SettleRecord.frame``), so a client switches on ``retry`` and keeps
# no class per kind (RT-PKG-A-FAILED-CHAT-TURN-SAYS-WHETHER-SENDING-IT-AGAIN-CAN-WORK). The four answers:
#
# * ``again``     — nothing ran and nothing has to change: send the same message (same id) again;
# * ``collect``   — the message landed: present the same id again later to collect its reply;
# * ``new_send``  — this id never runs again: sending again means a new message id;
# * ``fix_first`` — sending again fails the same way until something is changed.
#
# ``retryable`` is ``retry == "again"``. A word outside this vocabulary (a delegated kind, an untyped refusal)
# answers ``fix_first``: nothing proves a resend can work.
class RetryAdvice(StrEnum):
    """What sending again can do. See the module docstring."""

    AGAIN = "again"
    COLLECT = "collect"
    NEW_SEND = "new_send"
    FIX_FIRST = "fix_first"


#: Every chat error kind, decided. A kind added to :class:`ChatErrorKind` and left out raises at import.
_KIND_ADVICE: dict[ChatErrorKind, RetryAdvice] = {
    # -- the request itself has to change --------------------------------------
    ChatErrorKind.INVALID_REQUEST: RetryAdvice.FIX_FIRST,
    ChatErrorKind.UNSUPPORTED_PERSONA: RetryAdvice.FIX_FIRST,
    ChatErrorKind.PERSONA_INSTANCE_NOT_FOUND: RetryAdvice.FIX_FIRST,
    ChatErrorKind.PERSONA_INSTANCE_MISMATCH: RetryAdvice.FIX_FIRST,
    ChatErrorKind.RETIRED_PERSONA_INSTANCE: RetryAdvice.FIX_FIRST,
    ChatErrorKind.INVALID_CHAT_MODEL_OVERRIDE: RetryAdvice.FIX_FIRST,
    ChatErrorKind.CHAT_TURN_RETRY_TARGET_INVALID: RetryAdvice.FIX_FIRST,
    ChatErrorKind.IMAGE_INVALID: RetryAdvice.FIX_FIRST,
    ChatErrorKind.VISION_UNSUPPORTED: RetryAdvice.FIX_FIRST,
    ChatErrorKind.FILE_INVALID: RetryAdvice.FIX_FIRST,
    ChatErrorKind.ATTACHMENT_MISSING: RetryAdvice.FIX_FIRST,
    ChatErrorKind.QA_TURN_OVERRIDES_REFUSED: RetryAdvice.FIX_FIRST,
    ChatErrorKind.QA_TURN_OVERRIDES_INVALID: RetryAdvice.FIX_FIRST,
    ChatErrorKind.UNKNOWN_CHAT_SESSION: RetryAdvice.FIX_FIRST,
    ChatErrorKind.FOREIGN_CHAT_SESSION: RetryAdvice.FIX_FIRST,
    ChatErrorKind.CHAT_TURN_RESOLUTION_MISMATCH: RetryAdvice.FIX_FIRST,
    # The provider authored "this did not run", or none is set up: the same send meets the same wall.
    ChatErrorKind.CHAT_TURN_PROVIDER_REFUSED: RetryAdvice.FIX_FIRST,
    ChatErrorKind.CHAT_TURN_PROVIDER_UNAVAILABLE: RetryAdvice.FIX_FIRST,
    ChatErrorKind.CHAT_TURN_NOT_SUBMITTED: RetryAdvice.FIX_FIRST,
    # -- nothing ran and nothing has to change ---------------------------------
    ChatErrorKind.CHAT_BUSY: RetryAdvice.AGAIN,
    ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE: RetryAdvice.AGAIN,
    ChatErrorKind.CHAT_SESSION_PERSIST_FAILED: RetryAdvice.AGAIN,
    ChatErrorKind.CHAT_MODEL_OVERRIDE_PERSIST_FAILED: RetryAdvice.AGAIN,
    # -- the message landed: the same id collects it ---------------------------
    ChatErrorKind.CHAT_TURN_DUPLICATE_IN_FLIGHT: RetryAdvice.COLLECT,
    # The reply is durable and its projection is repaired on the same id's next presentation.
    ChatErrorKind.CHAT_PROJECTION_INCOMPLETE: RetryAdvice.COLLECT,
    # -- this id never runs again ----------------------------------------------
    ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN: RetryAdvice.NEW_SEND,
    ChatErrorKind.CHAT_TURN_BUDGET_EXHAUSTED: RetryAdvice.NEW_SEND,
}

#: Acceptance refusals (``runtime.chat.message`` before a worker starts) whose reason is not a chat error
#: kind and that a plain resend of the same id clears. Every other acceptance reason answers ``fix_first``.
_ACCEPT_AGAIN = frozenset(
    {
        "chat_turn_lock_unavailable",
        "chat_admission_busy",
        "history_in_progress",
        "accept_owner_unavailable",
        "chat_turn_history_unavailable",
        # The serve is draining: reconnect and resend the same turn_request_id.
        "draining",
    }
)


def retry_advice(reason: Any) -> RetryAdvice:
    """The retry answer for one failure word (an ``error_kind`` or an acceptance ``reason``)."""

    word = str(reason or "")
    try:
        return _KIND_ADVICE[ChatErrorKind(word)]
    except ValueError:
        return RetryAdvice.AGAIN if word in _ACCEPT_AGAIN else RetryAdvice.FIX_FIRST


def retry_fields(reason: Any) -> dict[str, Any]:
    """The two fields every chat-turn failure exit carries: ``retry`` and ``retryable``."""

    advice = retry_advice(reason)
    return {"retry": str(advice), "retryable": advice is RetryAdvice.AGAIN}


# ---------------------------------------------------------------------------
# import-time contract guards
# ---------------------------------------------------------------------------
#
# Raised, not asserted, so ``python -O`` cannot strip the contract — the same
# convention as ``mission_chat_turns._guard_turn_state_vocabulary``. Each guard
# encodes a way this vocabulary could go wrong silently: a state nobody
# classified as success-or-failure, an error kind belonging to no family (so
# nobody decided what it IS), or a classifier row producing a value outside the
# enums it claims to speak.
def _guard_turn_outcome_vocabulary() -> None:  # pragma: no cover - import contract
    states = set(ExecutionState)
    buckets = {
        "OK_EXECUTION_STATES": OK_EXECUTION_STATES,
        "FAILURE_EXECUTION_STATES": FAILURE_EXECUTION_STATES,
        "DUAL_VERDICT_EXECUTION_STATES": DUAL_VERDICT_EXECUTION_STATES,
    }
    names = sorted(buckets)
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            overlap = sorted(buckets[left] & buckets[right])
            if overlap:
                raise RuntimeError(
                    f"execution state(s) in both {left} and {right}: {overlap}"
                )
    unclassified = sorted(states - set().union(*buckets.values()))
    if unclassified:
        raise RuntimeError(
            f"execution state(s) belong to no verdict bucket: {unclassified}"
        )

    kinds = set(ChatErrorKind)
    family_names = sorted(_ERROR_KIND_FAMILIES)
    for index, left in enumerate(family_names):
        for right in family_names[index + 1 :]:
            overlap = sorted(_ERROR_KIND_FAMILIES[left] & _ERROR_KIND_FAMILIES[right])
            if overlap:
                raise RuntimeError(
                    f"error kind(s) in both {left} and {right}: {overlap}"
                )
    unfamilied = sorted(kinds - set().union(*_ERROR_KIND_FAMILIES.values()))
    if unfamilied:
        raise RuntimeError(f"error kind(s) belong to no family: {unfamilied}")

    # A delegated value must NOT also be spelled here — that is the second
    # authority this module exists to prevent.
    delegated = {
        value
        for values in DELEGATED_ERROR_KIND_SOURCES.values()
        for value in values
    }
    collisions = sorted(delegated & {str(kind) for kind in kinds})
    if collisions:
        raise RuntimeError(
            "error kind(s) are both owned here and delegated to a sibling "
            f"module: {collisions}"
        )

    # The classifier speaks only this vocabulary, and covers its whole input
    # domain (both booleans, both ways).
    domain = {(left, right) for left in (True, False) for right in (True, False)}
    missing = sorted(domain - set(_FAILURE_TABLE))
    if missing:
        raise RuntimeError(f"_FAILURE_TABLE does not cover {missing}")
    # The refusal outcome is checked exactly as a row is. It lives outside the
    # table on purpose (see its docstring) and an outcome outside the table is
    # precisely the thing a table-shaped guard stops seeing, so it is named
    # here rather than left to the reader to notice.
    for key, outcome in list(_FAILURE_TABLE.items()) + [
        ("PROVIDER_REFUSED_OUTCOME", PROVIDER_REFUSED_OUTCOME),
        ("PROVIDER_UNAVAILABLE_OUTCOME", PROVIDER_UNAVAILABLE_OUTCOME),
    ]:
        if outcome.execution_state not in states:
            raise RuntimeError(
                f"_FAILURE_TABLE[{key}] names a non-state {outcome.execution_state!r}"
            )
        if outcome.error_kind not in kinds:
            raise RuntimeError(
                f"_FAILURE_TABLE[{key}] names a non-kind {outcome.error_kind!r}"
            )
        if outcome.execution_state in OK_EXECUTION_STATES:
            raise RuntimeError(
                f"_FAILURE_TABLE[{key}] classifies a FAILURE as the success "
                f"state {outcome.execution_state!r}"
            )


def stamp_retry_answer(payload: dict[str, Any]) -> None:
    """Stamp a failed turn payload's retry answer in place, from its ``error_kind``; a reply is left as it is."""

    if payload.get("ok") is False:
        payload.update(retry_fields(payload.get("error_kind")))


def _guard_every_kind_decided() -> None:  # pragma: no cover - import contract
    undecided = sorted(set(ChatErrorKind) - set(_KIND_ADVICE))
    if undecided:
        raise RuntimeError(f"chat error kind(s) with no retry answer: {undecided}")
    overlap = sorted(_ACCEPT_AGAIN & {str(kind) for kind in ChatErrorKind})
    if overlap:
        raise RuntimeError(f"acceptance reason(s) shadow a chat error kind: {overlap}")


_guard_turn_outcome_vocabulary()
_guard_every_kind_decided()
