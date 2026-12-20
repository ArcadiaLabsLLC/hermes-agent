"""The INVERSE of the placement verb: one call takes an agent off the level.

``perform_agent_retire`` is to ``agent retire`` / ``runtime.agent.retire`` what
``agent_create.perform_agent_create`` is to the two create doors — the one
function both lanes answer with, so a lane switch cannot become a behaviour
change (placement plan D7, the UC-H1 rule applied to the other direction).

Why this exists at all, since the store already did the work
------------------------------------------------------------
``PersonaInstanceStore.retire`` has always archived BOTH halves — the roster row
into ``persona_instances_archive/<ts>_retire/``, and, through
``OfficeStore.archive_actors_for_instance``, every office actor bound to the
instance. So the inverse of a placement was never missing; what was missing was
a DOOR and a RECEIPT:

* there was no ``runtime.*`` method for it, so the launcher removed a deliberate
  placement through two unjoined lanes (a ``persona.instance.retire`` argv
  capability AND a ``runtime.office.remove``), and a half-state — actor archived
  with the row still live, or the reverse — was representable with nothing to
  detect it; and
* the office half was best-effort AND SILENT. Its outcome was discarded inside
  ``_archive_office_placements``, so "the desk is still on the canvas after the
  retire said it was gone" was a fact no caller could be told.

Both are answered here: ONE call archives both halves, and the ack NAMES every
actor it archived (``archived_actor_keys``) beside every one it could not
(``office_archive_failures``). An empty failures list is the positive claim that
every bound actor is off the level.

Idempotence, and why it is not a nicety
---------------------------------------
A remote client that lost the ack must be able to ask again (plan D11, and the
gateway's exactly-once obligation in §A.11). So a retire of an ALREADY-archived
id answers the same ack with ``already_retired: true`` rather than
``not_found`` — including the same ``archive_path`` and the same
``archived_actor_keys``, re-read from the archive rather than reconstructed, so
a retrying client resolves its intent on the replay exactly as it would have on
the original.

Idempotent is not the same as INERT, and treating them as the same was a bug
(D2). The replay used to only re-read; a live actor that had come back between
the two calls was therefore reported by neither arm, and "ask again" — the
operator's one obvious move when a desk is still on the canvas — was the single
gesture guaranteed to do nothing about it. The replay now sweeps live
placements bound to the instance and archives them, reporting per-actor
failures exactly as the fresh arm does. What stays identical is the ANSWER's
shape: same keys, ``already_retired`` still ``true``.

What a replay could still not report was the FIRST call's failures — they lived
only on the ack that was lost. Every retire now persists a receipt beside its
tombstone (``retire_receipt._write_retire_receipt``, H-H5) and the replay
carries it as ``first_attempt``, so "the desk did not archive and nobody can
ever be told which one" stops being a reachable state.

The refusal vocabulary is the store's, one-to-one
-------------------------------------------------
``PersonaInstanceRetireError.code`` is not re-spelled here. ``not_found`` maps to
``ERR_NOT_FOUND``, every code in ``CONFLICT_REASONS`` — ``instance_active`` —
to ``ERR_CONFLICT`` (any other code to ``ERR_HANDLER_FAILED``),
with ``data.reason`` carrying the code verbatim, because the
launcher decodes ``data.reason`` first and the numeric code second. A refusal
this lane invented would be a second vocabulary for one set of guards.

AX2 (2026-08-31) removed the store's two ASSIGNMENT guards, so
``assignment_active`` and ``assignments_unknowable`` left this vocabulary with
them — see :class:`persona_assignments.PersonaInstanceRetireError` for the
argument. Nothing here re-spelled them, which is why the change is one tuple and
one sentence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent_runtime.agents.create.agent_create.outcome import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
)
from agent_runtime.agents.identity.request_actor import request_actor

__layer__ = "lanes"

#: The ONE retire refusal that is not a store guard: the request never named a
#: target. Spelled like ``agent_create``'s ``persona_id_required`` so the two
#: verbs' missing-parameter refusals read the same way.
REASON_INSTANCE_ID_REQUIRED = "persona_instance_id_required"

#: Every ``PersonaInstanceRetireError.code`` that is a CONFLICT rather than a
#: missing target — the membership test the refusal mapping below reads. A code
#: the store raises that is in neither ``not_found`` nor this tuple answers
#: ``ERR_HANDLER_FAILED``: a guard nobody listed is not silently a conflict.
#: ``test_the_conflict_vocabulary_is_the_stores_own_raise_sites`` holds the
#: tuple equal to the store's raise sites.
CONFLICT_REASONS = (
    # ``canonical_persona_channel`` left with the canonical predicate
    # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): any instance retires.
    "instance_active",
)


@dataclass(frozen=True)
class AgentRetireRefusal:
    """One refused retire, in the vocabulary the RPC lane answers in."""

    code: int
    message: str
    data: dict[str, Any]


@dataclass(frozen=True)
class AgentRetireOutcome:
    """Exactly one of ``result`` / ``refusal`` is set."""

    result: dict[str, Any] | None = None
    refusal: AgentRetireRefusal | None = None


def _refused(code: int, message: Any, data: dict[str, Any]) -> AgentRetireOutcome:
    return AgentRetireOutcome(
        refusal=AgentRetireRefusal(code=code, message=str(message), data=data)
    )


def _canonical_instance_id(raw: Any) -> str | None:
    from agent_runtime.agents.identity.persona_assignments.identity import canonical_persona_instance_id
    from agent_runtime.vocabulary import safe_assignment_token

    token = safe_assignment_token(raw)
    if not token:
        return None
    return canonical_persona_instance_id(token) or token


def _gesture_correlation_id(raw: Any) -> str | None:
    """The gesture token off the params map, normalised EXACTLY as
    ``agent_create._request_from_params`` normalises its own.

    One spelling on purpose: the create half and the retire half of a single
    operator gesture must accept or reject the identical token, or a launcher
    that mints one id for both would find it on one event and not the other —
    which is the two-correlation-spaces defect in a subtler dress.

    ``safe_assignment_text`` is the LOOSER of the two fences this token passes.
    The payload-side ``store.normalize_correlation_id`` is the
    strict one and drops anything this lets through, so an illegal id reaches no
    event payload however it got here — this cap only decides what the ACK
    echoes.
    """

    from agent_runtime.vocabulary import safe_assignment_text

    if raw is None:
        return None
    return safe_assignment_text(raw, limit=200) or None


def _with_correlation(
    result: dict[str, Any], correlation_id: str | None
) -> dict[str, Any]:
    """Echo the gesture token onto an ack — ONLY when the caller sent one.

    ``agent_create``'s rule verbatim (``if request.correlation_id: result[...]``)
    and for its reason: a key stamped unconditionally would put ``None`` on
    every ack a script has ever parsed, and "absent" and "null" are not the same
    answer to "which gesture was this".

    Both arms go through here — the fresh ack and the REPLAY. The replay's
    ``reason``/``requested_by`` are already this call's rather than the first
    call's, on the stated grounds that echoing a payload nothing persisted would
    be inventing it; the token is the same kind of field and gets the same
    treatment, so a client that lost its ack and asked again joins the reply to
    the gesture it actually made.
    """

    if not correlation_id:
        return result
    return {**result, "correlation_id": correlation_id}


def _sweep_live_placements(
    instance_id: str,
    *,
    reason: str,
    correlation_id: str | None,
    requested_by: str | None = None,
) -> dict[str, Any]:
    """Archive every LIVE actor still bound to an already-retired instance.

    The replay's self-heal (D2). Same chokepoint the fresh arm reaches through
    ``retire_office._archive_office_placements``, and the same
    projection-fault posture: a fault in the office projection ITSELF is not one
    actor's fault, so it is reported with ``actor_key: None`` rather than a
    guess, and it never raises — the retirement is authoritative with or without
    the office projection, and a replay that raised would leave an operator
    unable to ask a second time at all.
    """

    try:
        from agent_runtime.office import OfficeStore

        return OfficeStore().archive_actors_for_instance(
            instance_id,
            reason=reason,
            correlation_id=correlation_id,
            requested_by=requested_by,
        )
    except Exception as exc:  # the retirement is authoritative regardless
        return {
            "archived": 0,
            "failed": 1,
            "archived_actor_keys": [],
            "failures": [
                {
                    "actor_key": None,
                    "workspace_id": None,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            ],
        }


def _already_retired_ack(
    store: Any,
    instance_id: str,
    tombstone,
    *,
    reason: str,
    requested_by: str | None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """The replay ack for an id whose row is already in the retire archive.

    Every DURABLE field is read back from the store — the archived row for the
    identity fields, the archive path for where it went, and the office archive
    for which actors left with it — so the replay agrees with the original ack
    on everything the original ack could promise. The two fields that are the
    REQUEST's rather than the store's (``reason``, ``requested_by``) are this
    call's, and that is deliberate: echoing the first call's reason would mean
    inventing a value from a payload nothing persisted.

    A replay also ARCHIVES (D2), and until 2026-08-27 it did not. The docstring
    here used to say "a replay archives nothing, so it can fail at nothing",
    which was the wedge's own words: measured live, a retire acked cleanly, a
    launcher re-pushed the archived actors as ``state: active``, and every
    subsequent retire answered ``already_retired: true`` while the desks stayed
    on the canvas — because this arm only ever RE-READ the archive and had no
    way to put back what something else had taken out. D1 stops the re-push at
    the store; this is the other half, because an install already wedged does
    not un-wedge itself by the fence arriving.

    So the replay sweeps live placements first and reports what it could not
    archive, exactly as the fresh arm does. ``archived_actor_keys`` is still
    RE-READ from the archive rather than taken from the sweep's return — the
    archive is the superset (another lane may have archived one earlier) and a
    replay names the union, never one call's list.

    ``first_attempt`` is the FIRST call's recorded ack (H-H5), and it is the one
    thing a replay could never previously recover. ``office_archive_failures``
    below is and stays THIS call's — the positive claim "every actor bound to
    this instance is off the level as of this answer" has to keep meaning that —
    so the first attempt's failures ride their own key rather than being unioned
    into a list whose emptiness is load-bearing. ``None`` when there is no
    receipt to read: a retire from before receipts existed, or one whose receipt
    would not write. That absence is the honest statement of what every replay
    used to answer silently.
    """

    from agent_runtime.vocabulary import PersonaInstance
    from agent_runtime.office import OfficeStore
    from agent_runtime.agents.identity.persona_assignments.retire_receipt import read_retire_receipt
    from agent_runtime.vocabulary import from_jsonable

    persona_id: str | None = None
    display_name: str | None = None
    mode: str | None = None
    try:
        row = from_jsonable(
            PersonaInstance, json.loads(tombstone.read_text(encoding="utf-8"))
        )
    except Exception:  # an unreadable tombstone is still a tombstone
        pass
    else:
        persona_id = row.persona_id
        display_name = row.display_name
        mode = row.mode
    # BEFORE the archived-keys read, so the keys this sweep just archived are in
    # the list the replay reports. The order is the whole self-heal: reading
    # first would answer with the wedge's own empty list and then quietly fix it.
    sweep = _sweep_live_placements(
        instance_id, reason="instance_reaped", correlation_id=correlation_id, requested_by=requested_by
    )
    office_archive_failures = list(sweep["failures"])
    try:
        archived_actor_keys = OfficeStore().archived_actor_keys_for_instance(instance_id)
    except Exception as exc:  # the office projection is never authoritative here
        # It is not authoritative, so the replay still answers — but the empty
        # list it answers with is no longer allowed to look like the positive
        # claim. The fault rides the SAME list the sweep's per-actor failures
        # ride, with ``actor_key: None`` because the read that failed was about
        # no single actor (C4).
        archived_actor_keys = []
        office_archive_failures.append(
            {
                "actor_key": None,
                "workspace_id": None,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
    return {
        "persona_instance_id": instance_id,
        "persona_id": persona_id,
        "display_name": display_name,
        "mode": mode,
        "reason": reason,
        "requested_by": requested_by,
        "archive_path": str(tombstone),
        "archive_dir": str(tombstone.parent),
        "archived_actor_keys": archived_actor_keys,
        # THIS call's failures, not the first call's. A replay now archives, so
        # it can fail, and an empty list is again the positive claim the fresh
        # arm makes with it: every actor bound to this instance is off the level
        # as of this answer. It is still NOT a claim about what the first call
        # found — that claim was the first ack's to make, which is why losing
        # that ack costs a client the earlier failures only, never the
        # identities.
        "office_archive_failures": office_archive_failures,
        # What the FIRST call reported, recovered from the receipt it persisted
        # beside the tombstone (H-H5) — or ``None`` when there is none to read.
        "first_attempt": read_retire_receipt(store, instance_id),
        "already_retired": True,
    }


def perform_agent_retire(
    params: dict[str, Any], *, authority: Any
) -> AgentRetireOutcome:
    """ONE call retires an agent: the roster row AND every actor bound to it.

    Params: ``persona_instance_id`` (required); ``reason`` and ``requested_by``
    (optional, normalised by the store exactly as ``persona instance retire``
    normalises them); ``correlation_id`` (optional, threaded and echoed).

    Result::

        {persona_instance_id, persona_id, display_name, mode, reason,
         requested_by, archive_path, archive_dir,
         archived_actor_keys: [...], office_archive_failures: [{actor_key,
         workspace_id, error}], already_retired, correlation_id?,
         retire_receipt_path?, retire_receipt_error?, first_attempt?}

    The last three are H-H5's, and they split by arm on purpose. The FRESH ack
    carries ``retire_receipt_path`` (``None`` plus ``retire_receipt_error`` when
    the receipt would not write) — where this call's outcome was recorded, so
    the client that is about to lose this ack knows whether it can be recovered.
    The REPLAY carries ``first_attempt``: the recorded first ack, or ``None``
    when there is none. Neither key appears on the other arm, because on the
    fresh arm ``first_attempt`` would point at itself and on the replay arm
    nothing was written to have a path.

    ``correlation_id`` is the LEVEL-MUTATION join, and it was this verb's alone
    to be missing (S8b). ``runtime.agent.create``, ``runtime.office.*`` and
    ``runtime.persona.prewarm`` all thread the gesture token onto the events
    they emit; a retire emitted ``office.actor.removed`` with no token, so one
    operator gesture's create half and delete half lived in two correlation
    spaces and no single grep joined them. It rides through
    ``PersonaInstanceStore.retire`` → ``_archive_office_placements`` →
    ``OfficeStore.archive_actors_for_instance`` → ``remove_actor`` → the
    ``office.actor.removed`` event, and it
    is echoed here — present on the ack ONLY when the caller sent one, so a call
    without it is byte-identical to before the key existed.

    ``already_retired`` is ``False`` for the call that did the work and ``True``
    for every replay of it. ``office_archive_failures`` entries carry
    ``workspace_id`` beside the two keys D11 names — additive, and the field an
    operator needs to go look at the desk that did not archive; a fault in the
    office projection ITSELF carries ``actor_key: None``, because it is not one
    actor's fault and naming one would be a guess.

    Authorization scope (plan §A.11 / D10-iv): this verb is **console**-scope —
    it mutates the level exactly as ``runtime.office.*`` does — and it is NOT on
    any peer-tier allowlist. An agent on one install never retires an agent on
    another; a remote OPERATOR (device tier) does.

    ``authority`` is the BACKSTOP for that scope (Stage A6, plan H-H13; option A,
    ``call-authorization-option-a.md``): the serve's ``AuthorizedCaller``, minted by the serve's dispatch or the
    CLI entry and asked again here, so the console tier is a property of this FUNCTION and not only of the
    dispatcher that usually calls it. Required: no authority, no retire.
    """

    from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal
    from agent_runtime.agents.identity.persona_assignments.errors import PersonaInstanceRetireError
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    # FIRST — before the id is even normalised. This refusal reads nothing and
    # writes nothing, which is the only honest place for a scope refusal to sit:
    # a caller who may not retire must not learn from the error code whether the
    # id they named exists.
    # MUTATION: skip this check and test_a_guarded_agent_verb_refuses_a_call_with_no_serve_authority sees a retire
    # with no authority remove an agent.
    denied = authority_refusal(authority, method="runtime.agent.retire", tier=TIER_CONSOLE)
    if denied is not None:
        return _refused(
            ERR_HANDLER_FAILED,
            f"runtime.agent.retire requires the {denied.tier} tier",
            denied.refusal_data(),
        )

    request = _read_request(params or {}, caller=authority.caller)
    if request is None:
        return _refused(
            ERR_INVALID_PARAMS,
            "persona_instance_id is required",
            {"reason": REASON_INSTANCE_ID_REQUIRED},
        )

    store = PersonaInstanceStore()
    try:
        result = store.retire(
            request.instance_id,
            reason=request.reason,
            requested_by=request.requested_by,
            correlation_id=request.correlation_id,
        )
    except PersonaInstanceRetireError as exc:
        return _replay_or_refuse(store, exc, request)

    # S2c: the roster moved; the archive tells the listing listeners, and devices announces it to every
    # paired install from there (``devices.gateway_announce.roster_moved``, registered by the process entry).
    return AgentRetireOutcome(
        result=_with_correlation({**result, "already_retired": False}, request.correlation_id)
    )


@dataclass(frozen=True)
class _RetireRequest:
    """The retire params, normalised once: the target and the three fields every arm echoes."""

    instance_id: str
    reason: str
    requested_by: str | None
    correlation_id: str | None


def _read_request(params: dict[str, Any], *, caller: Any | None) -> _RetireRequest | None:
    """The normalised request, or ``None`` when it names no target."""

    instance_id = _canonical_instance_id(params.get("persona_instance_id"))
    if not instance_id:
        return None
    return _RetireRequest(
        instance_id=instance_id,
        reason=params.get("reason") or "placement removed",
        # WHO asked, never null (RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT, review w1118a.53 D9): the
        # named ``requested_by``, else the caller the transport proved — Eternia over the install's socket
        # is the operator — else ``unknown``. One helper for every removal verb.
        # MUTATION: pass the bare param and test_eternias_retire_records_the_operator_on_the_receipt_and_both_events reddens.
        requested_by=request_actor(params.get("requested_by"), caller=caller),
        correlation_id=_gesture_correlation_id(params.get("correlation_id")),
    )


def _replay_or_refuse(store: Any, exc: Any, request: _RetireRequest) -> AgentRetireOutcome:
    """Answer a store refusal: the replay ack when the id is already in the retire archive, else the refusal.

    The store's code is carried verbatim as ``data.reason``: ``not_found`` answers
    ``ERR_NOT_FOUND``, a code in ``CONFLICT_REASONS`` ``ERR_CONFLICT``, any other
    ``ERR_HANDLER_FAILED``.
    """

    if exc.code == "not_found":
        # Asked AFTER the attempt, never before it, so the answer covers the
        # race as well as the replay: an id retired by another process
        # between a pre-flight probe and this call would have been refused
        # by a check-then-act version of this arm.
        tombstone = store.retired_instance_archive_path(request.instance_id)
        if tombstone is not None:
            return AgentRetireOutcome(
                result=_with_correlation(
                    _already_retired_ack(
                        store,
                        request.instance_id,
                        tombstone,
                        reason=request.reason,
                        requested_by=request.requested_by,
                        # The replay's sweep emits office writes of its own
                        # (D2), so the gesture token has to reach it or the
                        # self-heal lands in the unjoinable correlation
                        # space this verb's own S8b fix removed.
                        correlation_id=request.correlation_id,
                    ),
                    request.correlation_id,
                )
            )
        code = ERR_NOT_FOUND
    else:
        code = ERR_CONFLICT if exc.code in CONFLICT_REASONS else ERR_HANDLER_FAILED
    return _refused(
        code,
        exc.message,
        {
            "reason": exc.code,
            "persona_instance_id": exc.persona_instance_id,
            **exc.detail,
        },
    )
