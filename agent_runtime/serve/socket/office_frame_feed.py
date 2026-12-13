"""Office push, the WHOLE-FRAME half: re-wrap the stream hub's frames as office notifications.

WHOLE-FRAME LEGACY. Everything here exists because Eternia's Mission Control still reads the whole
snapshot frame, and the hub's patch batches are the only producer of the office delta. This module
is the one place the office lane reaches the stream (``agent_runtime.stream``'s attach log), the
patch scope (``agent_runtime.state_patches``) and the patch-coverage fold vocabulary.
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL deletes it with
the frame; the registry (``office_subscription_registry``) then has no hub to register on.

Operator ruling 2026-08-15, option (A). The office's delta lane already exists
and works: ``state_patches.emit_office_actor_patch`` writes an ``office_actor``
``upsert`` into the event log, and ``stream.patch_batch_frame`` assembles a
batch of them into ``{"type": "patch", base_offset, watermark, patches}``. The
only thing wrong with it is the ENVELOPE — a bare NDJSON frame with no
correlation rule, which is how a push could arrive and be dropped on the floor
with nothing to say so.

So this module adds no derivation. It registers with the SAME
:class:`~agent_runtime.serve_stream_hub.StreamHub` every stream client uses,
under a sink that re-wraps the frames it cares about as JSON-RPC
notifications. Three things follow from that choice, and each was a reason to
prefer it over tailing the event log a second time:

* one producer, so a patch cannot exist on one lane and not the other;
* an RPC subscriber COUNTS as a subscriber. This is load-bearing rather than
  incidental: the hub stops producing when its room empties, so once the
  launcher stops joining the legacy stream — the whole point of the ruling —
  a fan-out that merely OBSERVED the hub would observe a producer that had
  already exited, and the office would silently stop updating;
* backpressure, drop accounting and the bounded buffer are inherited whole.

What crosses, and what does not
-------------------------------
The sink is ADDRESSED where a frame is broadcast. A frame crosses when at least
one of its rows is scoped to this subscription's workspace by
:func:`~agent_runtime.state_patches.office_patch_scope` — the ONE authority for
that question, living beside the id builders it reads backwards, and called by
``_delta_touches_workspace`` here as well. A batch with nothing for this
workspace sends NOTHING, rather than a frame the client opens and discards.

That authority is single-homed because it was not, and the fork cost a silent
drop (task #57, RD-H1). The rule used to be restated privately here as "entity
is ``office_actor`` AND the id sits under ``"<workspace_id>/"``", which is what
``office_actor_patch_id`` was built for and was true of every row that could
promote — until WV-H3 (2026-08-16) let ``office_surface`` promote, whose id is
the BARE workspace id with no slash. A folder-only batch then failed both
conjuncts and was dropped with neither a patch nor a resync, against this
module's own rule below that a resync is recoverable and a dropped change is
not. Deriving the scope from the module that owns the id scheme is what makes
the next covered office entity a compile-and-test problem rather than a silent
one.

A ``hydrate`` or ``delta`` frame means the batch was NOT patch-coverable
(``batch_is_patch_coverable`` said no — a create moved ``actor_count``, an
archive rewrote the resurrection ledger), so there is no honest office patch to
send. That becomes :data:`OFFICE_RESYNC_METHOD` and the client re-subscribes.
An UNKNOWN frame type takes the same branch deliberately: a type this module
has not been taught is, by definition, a change it cannot express as a patch,
and the conservative direction is a refetch rather than a silent gap.

``heartbeat`` is skipped. It is the legacy lane's liveness signal and carries no
state; the subscribe lane's own bookmark/heartbeat is separate, undesigned work
and must not be faked out of this.

The baseline rule
-----------------
ONE rule absorbs two different seams, which is why it is stated as an offset
comparison rather than as two guards:

* :meth:`StreamHub.subscribe` deliberately restarts the producer so a late
  joiner's first frame is a hydrate. We do not want that hydrate — the
  subscribe REPLY already carried the baseline.
* the dispatcher emits a handler's reply AFTER the handler returns, so a patch
  pushed in between lands BEFORE the baseline it rebases on.

Both are "this frame is at or behind what the client already has", so both are
answered by dropping any frame whose ``watermark.event_offset`` does not exceed
the offset captured with the baseline. That capture happens under the office
lock in :mod:`agent_runtime.serve.rpc.serve_rpc`; here it is just a number.

"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.patch_coverage import HISTORICAL_FOLD_ENTITIES
from agent_runtime.serve.rpc.serve_rpc import notification
from agent_runtime.serve.socket.office_subscription_envelope import (
    OFFICE_PATCH_METHOD,
    OFFICE_RESYNC_METHOD,
    OFFICE_SUBSCRIBE_METHOD,
    event_offset_of,
)
from agent_runtime.state_patches import OFFICE_ACTOR_ENTITY, office_patch_scope
from agent_runtime.store import STATE_PATCHED_EVENT_TYPE

__layer__ = "lanes"

#: What an RPC office subscriber declares it can fold — the historical set PLUS
#: ``office_actor``, and the union half of that is the whole point.
#:
#: **Why not ``{office_actor}`` alone.** The accepted set is the INTERSECTION
#: over everybody attached to the shared producer
#: (:func:`~agent_runtime.patch_coverage.accepted_fold_entities`), and a client
#: that declares nothing contributes
#: :data:`~agent_runtime.patch_coverage.HISTORICAL_FOLD_ENTITIES`. A bare
#: ``{office_actor}`` therefore intersects to the EMPTY SET against any legacy
#: stream client in the room: nothing would be promotable for anyone, and the
#: persona-instance patch lane that works today would go dark the moment an
#: office subscriber joined. That is a regression wearing a fix's clothes, and
#: it is exactly what the intersection rule exists to make visible.
#:
#: **Why the superset is honest and not merely convenient.** A declaration is a
#: promise to fold, and this subscriber keeps it for every entity named.
#: :func:`office_patch_sink` discards every row that is not an ``office_actor``
#: under its own workspace — and a discard is a CORRECT fold for an entity a
#: subscriber does not track: the office lane is a projection of one
#: workspace's actors, not a read model of the whole core, so a persona-instance
#: patch fanned out to this sink leaves nothing it holds stale.
#:
#: **Why not widen HISTORICAL_FOLD_ENTITIES instead.** That constant is what a
#: client which said NOTHING is taken to fold, so widening it would declare
#: ``office_actor`` on behalf of every un-updated client in the field — see its
#: own comment: it may only name entities every fielded client already folds.
#: This one declares for exactly the subscriber that can keep the promise.
#:
#: **Since 2026-08-16 it is the FAIL-OPEN DEFAULT, not the authority.** It was
#: the authority while it was the only answer available: the constant is
#: SERVER-side, so it says what an office subscriber can fold in general and
#: cannot say what the CONNECTED one can. That gap is exactly the hole the
#: capability token opened (plan §V4) — the runtime could not learn whether this
#: client's fold had been widened, so it could never promote a lifecycle row on
#: this lane at all. ``runtime.office.subscribe`` now takes an optional
#: ``fold_entities``, and this constant is what an absent one resolves to:
#: today's behaviour for every client that has not been taught to declare.
#: Retiring it is deferred (D5) until no fielded launcher omits the param.
OFFICE_FOLD_ENTITIES: frozenset[str] = HISTORICAL_FOLD_ENTITIES | {OFFICE_ACTOR_ENTITY}

#: Frame types that are a FULL CORE for this lane's purposes: the batch was not
#: patch-coverable, so no office patch exists to forward.
_FULL_CORE_FRAME_TYPES = frozenset({"hydrate", "delta"})

#: The one frame type that ENUMERATES what it carried, and therefore the only
#: one whose relevance to a given workspace is decidable (see
#: :func:`_delta_touches_workspace`). A ``hydrate`` says only "here is
#: everything", which is precisely the case that cannot be scoped.
_ENUMERATED_FRAME_TYPE = "delta"

#: Realm-sync watermarks. A sync is scoped to a REALM and rewrites store state
#: from OUTSIDE this machine's own write lane; :func:`_delta_touches_workspace`
#: is asked about a WORKSPACE. The payload cannot answer that question, so the
#: answer is the conservative one — see the third arm's block comment.
_REALM_SYNC_EVENT_TYPES = frozenset(
    {"realm.sync.pulled", "realm.sync.published", "realm.sync.reverted"}
)


def _delta_touches_workspace(frame: dict[str, Any], workspace_id: str) -> bool | None:
    """Did this uncovered batch carry anything for ``workspace_id``?

    ``True``/``False`` when the frame's ``events`` list can be read; ``None``
    when it cannot — a THIRD answer, not a False, because a frame this function
    cannot enumerate is exactly the case where the conservative resync is the
    honest reply. Coercing it to "no" would silently drop a change.

    Why this is answerable at all: a coalesced ``delta`` carries ``events`` —
    one redaction-safe block per batched event, built by ``stream._delta_entity``
    — so the frame already says what it was about. Two things count as touching
    this workspace, and they are different facts rather than one restated:

    * an ``office.*`` domain event whose payload names this ``workspace_id``
      (the surface/actor writes that are uncovered ON PURPOSE and genuinely need
      a refetch here);
    * a ``state.patched`` whose office scope IS this workspace — a patch that rode
      in an UNCOVERABLE batch, i.e. one demoted by something else in the same
      drain. The office row moved and this lane is not getting a patch frame for
      it, so it must refetch. Scoped by
      :func:`~agent_runtime.state_patches.office_patch_scope`, the SAME authority
      the patch sink below uses: this arm read ``office_actor`` only, and while it
      happened to be saved for folder writes by the ``office.*`` arm above, "saved
      by its neighbour" is not an invariant — the twin that was NOT saved dropped
      the change outright (task #57).
    * a REALM-SYNC watermark (:data:`_REALM_SYNC_EVENT_TYPES`) — see below.

    Everything else — an agent's turn, a board write, another workspace's
    office — moved nothing this subscriber holds.
    """

    events = frame.get("events")
    if not isinstance(events, list):
        return None
    for entry in events:
        if not isinstance(entry, dict):
            return None
        event = entry.get("event")
        if not isinstance(event, dict):
            return None
        event_type = event.get("type")
        if not isinstance(event_type, str):
            return None
        payload = event.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        if event_type in _REALM_SYNC_EVENT_TYPES:
            # THE THIRD ARM, and the only one that answers True without reading
            # the payload — because the payload cannot answer the question.
            # ``realm.sync.pulled`` carries ``{realm_id, changed, artifacts}``
            # (``realm_sync._append_realm_sync_event``): no workspace, no office
            # scope. A sync is scoped to a REALM and this function is asked about
            # a WORKSPACE, so the honest answer is the same one the ``None``
            # branches above already get — the module's stated rule for a
            # question it cannot answer ("A resync is recoverable; a dropped
            # change is not", see ``office_patch_sink``) — spelled as an explicit
            # True so the reason is legible at the arm.
            #
            # WHY NOT WIDEN THE PAYLOAD instead. Adding ``workspace_ids`` to the
            # sync events was considered and rejected: the EventLog has a 4 KB
            # payload cap, a realm with many workspaces would blow it, and a
            # TRUNCATED list is a silent drop — the exact failure class this arm
            # exists to refuse. The conservative arm costs one refetch per realm
            # sync, which is bounded by operator gestures.
            #
            # Both members earn their place. ``.pulled`` is the inbound half
            # (a pull rewrites office rows through
            # ``office_sync.apply_office_pull``); ``.published`` is the outbound
            # half and fires TODAY — publish rewrites ``office_baseline.json``,
            # which flips every actor's DERIVED ``unpublished`` marker with no
            # office event of its own, so a published canvas keeps rendering
            # "unpublished" desks until something else moves.
            return True
        if event_type.startswith("office."):
            # An office event that does not name its workspace is unplaceable,
            # and unplaceable takes the conservative arm like every other
            # ambiguity on this lane.
            named = payload.get("workspace_id")
            if not isinstance(named, str) or not named:
                return None
            if named == workspace_id:
                return True
            continue
        if event_type == STATE_PATCHED_EVENT_TYPE:
            if office_patch_scope(payload) == workspace_id:
                return True
    return False

#: Carries no state, so it is neither a patch nor a resync.
_LIVENESS_FRAME_TYPES = frozenset({"heartbeat"})
#: Carries state, but none an office canvas folds: the ``running_work`` section
#: alone, shipped when a chat turn ends. Taught here rather than left to the
#: unknown-type branch, which would resync every office subscriber (and restart
#: the shared producer) once per finished turn. ``persona_chat_turn`` (one chat
#: root's turn sections, plan h-turn1 §2 C1) for the same reason: it replaces the
#: turn batch's ``delta``, which this lane already skipped as touching no
#: workspace, so skipping it here is exactly today's behaviour for that batch.
_NON_OFFICE_STATE_FRAME_TYPES = frozenset({"running_work", "persona_chat_turn"})


def office_patch_sink(
    *,
    workspace_id: str,
    baseline_offset: int,
    emit: Callable[[dict[str, Any]], None],
) -> Callable[[dict[str, Any]], None]:
    """Adapt stream frames to office notifications for ONE subscriber.

    Returned as a closure rather than a method so it can be unit-tested against
    hand-built frames without a hub, a socket or a serve loop — the filtering
    rules are where this lane can go quietly wrong, and they deserve a test that
    is not an integration test.
    """

    def _deliver(frame: dict[str, Any]) -> None:
        if not isinstance(frame, dict):
            return
        frame_type = frame.get("type")
        if frame_type in _LIVENESS_FRAME_TYPES or frame_type in _NON_OFFICE_STATE_FRAME_TYPES:
            return
        watermark = frame.get("watermark") or {}
        event_offset = event_offset_of(watermark)
        # THE BASELINE GATE RUNS BEFORE THE TYPE BRANCH, and that ordering is
        # the whole rule rather than a detail.
        #
        # It was written the other way round first, and the lane did not work:
        # `StreamHub.subscribe` deliberately restarts the producer so a late
        # joiner's first frame is a HYDRATE — a full core — which the type
        # branch answered with an unconditional resync. That is a LOOP, not a
        # slow start: the client resyncs, re-subscribes, the hub restarts the
        # producer, the new hydrate resyncs it again, and every other
        # subscriber on that shared producer pays a fresh core each lap. The 23
        # fake-hub tests could not see it, because a fake never delivers a
        # frame nobody asked for.
        #
        # Stated positively: a frame at or behind what the subscribe reply
        # already carried has nothing to tell this client, WHATEVER its type.
        # Only frames that are genuinely new get classified.
        if event_offset is not None and event_offset <= int(baseline_offset or 0):
            return
        if frame_type != "patch":
            # SCOPED (office fold-promotion plan O-H4, 2026-08-16). An uncovered
            # batch used to resync EVERY office subscription runtime-wide, which
            # meant an agent's turn, a board write or another workspace's office
            # edit each cost this lane a full re-subscribe — and a re-subscribe
            # restarts the shared producer, billing every OTHER subscriber a
            # fresh ~822 KB core for a frame that carried nothing for anyone
            # here. Background activity alone could walk the client up the
            # 250ms→500ms→1s backoff and park it at 5 in 60s, which is the park
            # threshold being consumed by noise instead of by defects.
            #
            # Only a ``delta`` is scopable, and the asymmetry is the rule rather
            # than an optimisation: a delta ENUMERATES its batch (``events``), so
            # its relevance is decidable; a hydrate says "here is everything" and
            # a type this module has not been taught says nothing at all. Both
            # keep the unconditional resync — upstream's ``full`` bit, by
            # another name.
            #
            # CAVEAT for a future stream-less client: skipping is sound TODAY
            # because the stream lane owns read-model currency and this
            # subscriber's canvas is a projection of one workspace. A client
            # whose only lane is this one would need the skip path to advance a
            # bookmark before this rule could carry it alone.
            if frame_type == _ENUMERATED_FRAME_TYPE and (
                _delta_touches_workspace(frame, workspace_id) is False
            ):
                return
            # Includes the unknown-type branch on purpose — see the module
            # docstring. A resync is recoverable; a dropped change is not.
            #
            # An UNPLACEABLE frame (no readable watermark) reaches here too, and
            # must: the gate above deliberately does not fire without an offset,
            # because silently dropping a frame we cannot place would turn the
            # one recoverable outcome into the unrecoverable one.
            emit(
                notification(
                    OFFICE_RESYNC_METHOD,
                    {
                        "workspace_id": workspace_id,
                        "reason": "full_core"
                        if frame_type in _FULL_CORE_FRAME_TYPES
                        else "unknown_frame_type",
                    },
                )
            )
            return
        rows = [patch for patch in frame.get("patches") or [] if isinstance(patch, dict)]
        # ONE SCOPE AUTHORITY (RD-H1 / task #57). This was a private restatement
        # of the id scheme that knew only ``office_actor`` and its slash-prefixed
        # id — so when WV-H3 widened what may PROMOTE to include ``office_surface``
        # (bare workspace id, no slash), a folder-only frame failed BOTH conjuncts
        # and took the bare ``return`` below: no patch, no resync, the change gone.
        # ``office_patch_scope`` lives beside the id builders it reads backwards,
        # and ``_delta_touches_workspace`` above calls the same function, so the
        # promotion vocabulary and this lane's scope can no longer fork.
        in_scope = any(office_patch_scope(patch) == workspace_id for patch in rows)
        if not in_scope:
            # Addressed, not broadcast: a batch that moved another workspace's
            # actors is not this subscriber's business and costs it nothing.
            # UNCHANGED by the completeness fix below — nothing in scope still
            # means nothing sent.
            return
        # THE WHOLE BATCH, not this workspace's rows (office fold-promotion plan
        # §V6, 2026-08-16). This used to forward a workspace-FILTERED subset
        # stamped with the FULL batch's watermark, and that combination is a
        # silent data-loss race the moment mixed batches start promoting:
        #
        # The launcher folds BOTH transports into ONE `MissionReadModel` with
        # ONE sequence and a `base == held` gate. A delete gesture's batch is
        # `[persona_instance remove, office_actor remove]`. Under the old filter
        # this lane forwarded only the office row while CLAIMING the full span —
        # so if it folded first, the stream lane's frame at the same watermark
        # was dropped as stale and the persona remove NEVER APPLIED. Silently
        # stale roster, unrecoverable by any gate, because the watermark says
        # the span was already applied.
        #
        # Forwarding whole is the cheap half of the fix (O-L2 is the per-row
        # `seq` half). It is affordable by construction: every row is bounded by
        # the 4 KB EventLog payload cap, and the client's fold already handles
        # every entity — one body for both lanes — so a row it does not track is
        # a correct no-op rather than an error. It also stops being a special
        # case the day the launcher leaves the second producer behind (D7).
        #
        # The rows are NOT re-filtered by entity either: a `persona_instance`
        # row in this batch is real state at this watermark, and dropping it
        # while claiming the watermark is the same bug one entity over.
        emit(
            notification(
                OFFICE_PATCH_METHOD,
                {
                    "workspace_id": workspace_id,
                    "base_offset": frame.get("base_offset"),
                    "watermark": watermark,
                    "patches": rows,
                },
            )
        )

    return _deliver


def office_drop_handler(
    *, workspace_id: str, emit: Callable[[dict[str, Any]], None]
) -> Callable[[str, dict[str, Any]], None]:
    """The hub's ``on_drop`` for one subscriber: a dropped subscriber missed frames by
    definition, so tell it to refetch. Best-effort — the drop may itself be a dead socket."""

    def _on_drop(_key: str, payload: dict[str, Any]) -> None:
        try:
            emit(
                notification(
                    OFFICE_RESYNC_METHOD,
                    {
                        "workspace_id": workspace_id,
                        "reason": str(payload.get("reason") or "subscription_dropped"),
                    },
                )
            )
        except Exception:
            pass

    return _on_drop


def log_office_attach(
    *,
    connection: str,
    workspace_id: str,
    baseline_offset: int,
    reason: str,
    replaced: bool,
    producer_restarted: bool,
) -> None:
    """One line per office attachment in the serve child's OWN log (the receipt on ``log``
    fires only on a re-baseline; without this "is the push lane attached?" is unanswerable
    from the log the operator has)."""

    from agent_runtime.stream import log_stream_attach

    log_stream_attach(
        op=OFFICE_SUBSCRIBE_METHOD,
        purpose="office_patch",
        connection=connection,
        workspace=workspace_id,
        baseline_offset=baseline_offset,
        reason=reason,
        replaced=replaced,
        producer_restarted=producer_restarted,
    )
