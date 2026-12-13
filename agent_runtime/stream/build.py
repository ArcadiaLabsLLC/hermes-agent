"""One core build with liveness: the one-shot predicate, the daemon build job,
the liveness envelope around it, and the full-core batch frames."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Iterator
from typing import Any

from .. import demote_core_reuse
from ..core_cache.lane import REFUSAL_CORE_BEHIND_FRAME, close_cache_lane
from ..core_cache.shadow import shadow_validate
from agent_runtime.vocabulary import Event
from ..parity import core_event_offset
from ..patch_coverage import PERSONA_CHAT_OPEN_CAPABILITY, PERSONA_CHAT_TURN_CAPABILITY, RUNNING_WORK_SECTION_CAPABILITY, batch_required_fold_tokens, normalize_fold_entities
from agent_runtime.serve.socket.request_control import request_cancelled
from ..resident_core.read import answer_hydrate
from ..resident_core.sections import BUILD_ROLE_SECTIONS, section_core_for
from ..resident_core.threads import batch_moves_thread_ancestry, steered_core
from ..snapshot.build import build_snapshot
from ..snapshot.receipts import BUILD_ROLE_REUSED

from .build_policy import _defer_demote_build_for_active_turns, _log_snapshot_build
from .frames import batch_carries_patch_rows, batch_changes_running_work_presence, batch_is_running_work_only, batch_opens_a_chat, batch_turn_roots, delta_batch_frame, heartbeat_frame, patch_batch_frame, persona_chat_turn_frames, running_work_section_frame
from .fold_variants import fold_variants_frame
from .vocabulary import BATCH_REASON_DEMOTE, DEFAULT_STREAM_CALLER, FRAME_HEARTBEAT, _SNAPSHOT_CANCEL_POLL_SECONDS, logger

__layer__ = "lanes"


def _bounded_sleep(poll_interval_seconds: float) -> None:
    """Sleep the poll interval in cancellation-latency-bounded slices."""

    remaining = max(0.01, float(poll_interval_seconds))
    while remaining > 0 and not request_cancelled():
        interval = min(_SNAPSHOT_CANCEL_POLL_SECONDS, remaining)
        time.sleep(interval)
        remaining -= interval


def _is_one_shot(max_frames: int | None) -> bool:
    """Is this request's whole budget one frame?

    Its own predicate because two different boot-lane decisions turn on it and
    they must not drift apart: the stale-first core is refused for a one-shot,
    and the boot build's liveness heartbeats must not consume its budget. Both
    exist so that ``harness stream --max-frames 1`` — the launcher's forced-
    refresh lane — always answers with an AUTHORITATIVE core, never with a stale
    one and never with a heartbeat carrying nothing.
    """

    return max_frames is not None and int(max_frames) <= 1


class _SnapshotBuildJob:
    """Finite daemon build used by the stream's liveness envelope.

    Snapshot construction is synchronous and can involve filesystem parsing.
    Running it on a daemon worker lets the stream generator keep emitting the
    already-applied watermark as a heartbeat and observe cooperative request
    cancellation. A cancelled consumer does not wait for a finite build to
    finish; the build may complete in the background and remains protected by
    ``build_snapshot``'s existing coalescing contract.
    """

    def __init__(
        self,
        *,
        caller: str = DEFAULT_STREAM_CALLER,
        accept_inflight: bool = False,
        reason: str | None = None,
        one_shot: bool = False,
    ) -> None:
        #: Whether this job may RIDE a build that is already running rather than
        #: waiting for the next one. Load-bearing for exactly one caller and
        #: default-off for every other, which is why it is a field rather than a
        #: constant: the boot hydrate is the one place ``build_snapshot`` names
        #: as safe for it (its frame carries its own watermark and the tail
        #: resumes from exactly that offset, so nothing is lost — see that
        #: function's own argument). Moving the boot build onto this job WITHOUT
        #: carrying the flag would have made every boot pay a second full build
        #: behind the serve's prewarm, silently: the receipt would still say
        #: ``reason=hydrate`` and only a second ``role=led`` line per boot would
        #: have shown it.
        self.accept_inflight = bool(accept_inflight)
        #: A ``--max-frames 1`` hydrate: answered with the launch's saved core
        #: while its rebuild runs (``resident_core.read``), since it has no
        #: second frame to replace a stale one with but the hub stream does.
        self.one_shot = bool(one_shot)
        self.done = threading.Event()
        self.snapshot: dict[str, Any] | None = None
        self.error: BaseException | None = None
        #: Wall time of this job's wait for a core, measured ON the build
        #: thread. Taken here rather than around ``job.done.wait`` because that
        #: wait polls at ``_SNAPSHOT_CANCEL_POLL_SECONDS``, which would round
        #: every build up by as much as 100ms. Set before ``done`` so any reader
        #: that has observed completion has also observed the number. It is a
        #: WAIT, not necessarily a build: the coalescer may hand this job a copy
        #: of somebody else's build, which is what ``build_info`` records.
        self.elapsed_ms: int | None = None
        #: Filled by the builder: role / caller / generation / build_ms. See
        #: :func:`agent_runtime.snapshot.build_snapshot`.
        self.build_info: dict[str, Any] = {"caller": caller}
        if reason:
            # The trigger's second half on the build's own receipt (h-snap-worker).
            self.build_info["reason"] = reason

    def run(self) -> None:
        started = time.monotonic()
        try:
            # A hydrate (the only ``accept_inflight`` job) is answered from the
            # serve's resident core when it is applied through the log's end:
            # no build, and no ride on one (``resident_core.read``).
            # MUTATION: drop this consult and test_a_one_shot_at_the_log_end_is_the_resident_core_and_no_build reddens.
            resident = (
                answer_hydrate(
                    caller=str(self.build_info.get("caller")), build_info=self.build_info, one_shot=self.one_shot
                )
                if self.accept_inflight
                else None
            )
            self.snapshot = resident if resident is not None else build_snapshot(
                accept_inflight=self.accept_inflight, build_info=self.build_info
            )
        except BaseException as exc:  # re-raised on the stream worker
            self.error = exc
        finally:
            self.elapsed_ms = int((time.monotonic() - started) * 1000)
            self.done.set()


def _build_with_liveness(
    job: _SnapshotBuildJob,
    *,
    heartbeat_offset: int | None,
    heartbeat_interval_seconds: float,
    emit_liveness: bool = True,
) -> Iterator[dict[str, Any]]:
    """Run ``job`` on a daemon worker, yielding liveness until it finishes.

    Shared by the two lanes that pay for a full core inside a stream: the boot
    hydrate and an uncovered batch. It owns exactly what the two have in common
    and nothing either of them decides — the worker, the
    ``_SNAPSHOT_CANCEL_POLL_SECONDS`` wait, the ``request_cancelled`` probe, the
    heartbeat cadence, and the ``snapshot_build`` activity block. Which FRAME
    the finished build becomes and which receipt it bills stay at each call
    site, because those are the parts that differ and folding them in would
    have needed a discriminator argument per difference — a helper shaped like
    a switch, which is how one loop becomes two loops wearing one name.

    ``heartbeat_offset`` is the watermark to advertise, and the two callers
    answer it differently on purpose. A batch build keeps the last APPLIED
    offset: advertising the drained batch's future offset would make the
    launcher infer a missed delta and start a second hydrate while this build is
    perfectly healthy. A BOOT build has no applied core at all, so its honest
    answer is ``None`` — ``heartbeat_frame``'s own contract, "liveness without a
    position … must not be stamped ``0``", which every watermark-gated reader
    would take as a real cursor at the head of the log.

    Returns EARLY on cancellation, leaving ``job.done`` unset; callers re-probe
    ``request_cancelled()`` before touching the result, exactly as they must
    after any generator that can return without finishing.

    ``emit_liveness=False`` still runs and waits for the build — it only
    suppresses the frames. See ``_is_one_shot``.
    """

    started = time.monotonic()
    threading.Thread(
        target=job.run,
        name="harness-stream-snapshot",
        daemon=True,
    ).start()
    heartbeat_interval = max(0.05, float(heartbeat_interval_seconds or 0.05))
    next_heartbeat = started + heartbeat_interval
    while not job.done.wait(_SNAPSHOT_CANCEL_POLL_SECONDS):
        if request_cancelled():
            return
        current = time.monotonic()
        if current >= next_heartbeat:
            if emit_liveness:
                yield heartbeat_frame(
                    offset=heartbeat_offset,
                    activity={
                        "kind": "snapshot_build",
                        "state": "busy",
                        "elapsed_ms": int((current - started) * 1000),
                    },
                )
            next_heartbeat = current + heartbeat_interval


def _defer_for_active_turns(batch: list[tuple[int, Event]], *, reason: str, caller: str) -> None:
    """Hand the demote deferral this batch's running-work fact, then let it decide.

    A batch that itself carries running-work presence (a turn's START or END
    row) is never held behind the demote hold — a second console should see the
    turn appear in about a second, not after ``SNAPSHOT_DEMOTE_DEFERRAL_MAX_MS``.
    The fact is the batch's, read here; the hold policy stays in
    ``build_policy``. Kept beside ``_build_with_liveness`` so the full-core
    batch builder stays under the W0-G7 floor.
    """

    _defer_demote_build_for_active_turns(
        reason=reason, caller=caller, moves_running_work=batch_changes_running_work_presence(batch)
    )


def _reused_core_frames(
    batch: list[tuple[int, Event]], *, last_offset: int, reason: str, caller: str,
) -> list[dict[str, Any]] | None:
    """W3-H2's reuse (see :func:`_full_core_batch_frames`): the frames a demote answers off the
    core an earlier demote built at this offset — ``[]`` for a cancelled consumer — or ``None``
    when there is none to reuse and the batch builds."""

    reused = (
        demote_core_reuse.consult(floor=last_offset)
        if reason == BATCH_REASON_DEMOTE
        else None
    )
    if reused is None:
        return None
    if request_cancelled():
        # The same probe the build arm makes on the way out. A reuse has no
        # wait to interrupt, but a consumer that cancelled before this batch
        # was reached must not be handed a frame just because answering it
        # became cheap.
        return []
    # No build, no worker, no liveness: there is nothing to be live DURING.
    # ``build_ms`` rides from the reused core's own envelope so the receipt
    # still names what the frame's core cost to make.
    frame = delta_batch_frame(batch, snapshot=reused)
    _log_snapshot_build(
        reason=reason,
        waited_ms=0,
        offset=(frame.get("watermark") or {}).get("event_offset"),
        events=len(batch),
        snapshot=reused,
        build_info={
            "caller": caller,
            "role": BUILD_ROLE_REUSED,
            "generation": None,
        },
        core_source=demote_core_reuse.CORE_SOURCE_REUSED_SAME_OFFSET,
    )
    return [frame]


def _full_core_batch_frames(
    batch: list[tuple[int, Event]],
    *,
    base_offset: int,
    heartbeat_interval_seconds: float,
    reason: str = "full_core",
    caller: str = DEFAULT_STREAM_CALLER,
) -> Iterator[dict[str, Any]]:
    """Emit liveness while one uncovered batch builds its authoritative core.

    ``reason`` names why this batch is paying for a full core — it is the
    caller's classification, not something this function can re-derive, and it
    is what makes the emitted ``snapshot_build`` line actionable. ``caller``
    names WHO is paying, which this function likewise cannot re-derive: the same
    generator serves the serve hub and a terminal.

    **THE CORE MUST REACH THE OFFSET IT IS ABOUT TO BE STAMPED WITH (MCF-Q1).**
    This lane is the designated CARRIER of everything the patch lane cannot
    express (``patch_coverage``: "The demote to a full core is what carries
    it"), and that design assumes the core it demotes to is FRESH. When it is
    not, the frame is the worst shape this producer can emit: a ``delta`` at an
    offset strictly ahead of the client's, whose core the launcher applies
    WHOLESALE — so a section present only via folded patches (a persona instance
    dragged onto the canvas seconds ago) is replaced away by the older core's
    complete copy of that section, while everything that predates the core
    survives. That asymmetry is the 2026-08-21 "the new agent disappears, the old
    one does not" report.

    The producer of a stale core here is the boot cache lane, and closing that
    lane's window correctly (``shadow_validate``) is the root fix — but
    it is NOT sufficient, which is why this guard is not belt-and-braces. The
    operator's log shows the same shape on 2026-08-20 at 18:30:11 and 18:38:43,
    where the boot's shadow validation DIVERGED and closed the window about ten
    seconds in: the erasing frames landed inside a window that was going to close
    anyway. Only a check at the frame — where the core and the offset it is about
    to be stamped with are both in hand — refuses that one.

    ``7204896978`` established this invariant INSIDE a build (an offset stamped
    ahead of the content it was read from); this is the same invariant one layer
    out, over a core the builder handed back rather than built. The check costs
    two dict lookups and fires only when the invariant is already broken.

    **W3-H2: the second demote at one offset does not build again.** Three
    ``role=led`` demote builds landed at offset 89961793 in the operator's log
    on 2026-08-22, each ~3 s, each writing back the same fingerprint. The
    coalescer cannot merge them because they are SEQUENTIAL, not concurrent —
    see ``demote_core_reuse`` for why a positional check makes reuse safe where
    riding an in-flight build is not. The reuse is of the CORE only: this
    function still builds and yields a complete frame for every caller, which is
    what the BO-1 convergence-pair invariant requires.
    """

    last_offset = int(batch[-1][0] or 0)
    reuse = _reused_core_frames(batch, last_offset=last_offset, reason=reason, caller=caller)
    if reuse is not None:
        yield from reuse
        return

    # Stage 5: stand aside for a live agent run before paying for a full core.
    # Placed AFTER the reuse gate on purpose — a reuse builds nothing, so there
    # is no CPU to yield and nothing to wait for — and BEFORE the job so the
    # wait is not held while a worker thread is already running. Bounded by
    # ``SNAPSHOT_DEMOTE_DEFERRAL_MAX_MS`` and a no-op on every lane but demote.
    _defer_for_active_turns(batch, reason=reason, caller=caller)
    if request_cancelled():
        return

    job = _SnapshotBuildJob(caller=caller, reason=reason)
    if reason == BATCH_REASON_DEMOTE:
        # A demote kind the section table names, with the resident core held at
        # this batch's base: re-read just those sections (``resident_core.sections``);
        # the job above is then never started.
        # MUTATION: drop this arm and test_a_task_activity_batch_re_reads_the_workspace_rows_only reddens.
        sectioned = _section_rebuilt_frame(batch, base_offset=base_offset, caller=caller)
        if sectioned is not None:
            yield sectioned
            return
    # Keep the watermark at the last APPLIED core — see ``_build_with_liveness``
    # for why this caller answers ``heartbeat_offset`` differently from the boot.
    yield from _build_with_liveness(
        job,
        heartbeat_offset=base_offset,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
    )
    if request_cancelled():
        return
    if job.error is not None:
        raise job.error
    if job.snapshot is None:
        raise RuntimeError("snapshot build completed without a result")
    core_offset = core_event_offset(job.snapshot)
    if core_offset is not None and core_offset < last_offset:
        # The ONE reachable producer of this shape is the boot cache lane: a
        # genuine build in this lane cannot be behind, because the batch was
        # DRAINED before the build started and this job never rides an in-flight
        # one (``accept_inflight`` is default-off here, deliberately). So the
        # answer is to stop the lane and pay for the build once, rather than to
        # ship a frame whose watermark is a lie about its own core.
        close_cache_lane(
            reason=REFUSAL_CORE_BEHIND_FRAME,
            caller=caller,
            detail=f"core_offset={core_offset} frame_offset={last_offset}",
        )
        job = _SnapshotBuildJob(caller=caller, reason=REFUSAL_CORE_BEHIND_FRAME)
        yield from _build_with_liveness(
            job,
            heartbeat_offset=base_offset,
            heartbeat_interval_seconds=heartbeat_interval_seconds,
        )
        if request_cancelled():
            return
        if job.error is not None:
            raise job.error
        if job.snapshot is None:
            raise RuntimeError("snapshot build completed without a result")
    frame = delta_batch_frame(batch, snapshot=job.snapshot)
    if reason == BATCH_REASON_DEMOTE:
        # Held for the NEXT demote build only, and keyed on this core's own
        # pre-build watermark rather than on a stat taken now — see
        # ``demote_core_reuse.remember`` for the direction argument.
        demote_core_reuse.remember(job.snapshot)
    if job.elapsed_ms is not None:
        _log_snapshot_build(
            reason=reason,
            waited_ms=job.elapsed_ms,
            offset=(frame.get("watermark") or {}).get("event_offset"),
            events=len(batch),
            snapshot=job.snapshot,
            build_info=job.build_info,
            # MUTATION: drop this argument and test_a_demote_line_names_the_event_kinds_that_paid reddens.
            kinds=batch_event_kinds(batch) if reason == BATCH_REASON_DEMOTE else None,
        )
    yield frame


def _section_rebuilt_frame(batch: list[tuple[int, Event]], *, base_offset: int, caller: str) -> dict[str, Any] | None:
    """The demoted batch's ``delta`` frame over a section-rebuilt core, or ``None``."""

    started = time.monotonic()
    answer = section_core_for(batch, base_offset=base_offset)
    if answer is None:
        return None
    core, sections, timings = answer
    frame = delta_batch_frame(batch, snapshot=core)
    _log_snapshot_build(
        reason=BATCH_REASON_DEMOTE,
        waited_ms=int((time.monotonic() - started) * 1000),
        offset=(frame.get("watermark") or {}).get("event_offset"),
        events=len(batch),
        snapshot=core,
        build_info={"caller": caller, "role": BUILD_ROLE_SECTIONS, "generation": None},
        kinds=batch_event_kinds(batch),
    )
    logger.info(
        "resident_core sections=%s ms=%s offset=%s",
        "+".join(sorted(sections)),
        ",".join(f"{name}:{ms}" for name, ms in sorted(timings.items())) or "-",
        (frame.get("watermark") or {}).get("event_offset"),
    )
    return frame


def _steered_delta_frame(batch: list[tuple[int, Event]], patch: dict[str, Any]) -> dict[str, Any] | None:
    """A steer's ``delta`` over the resident core with its channel threads re-derived
    (``resident_core.threads``), or ``None`` and the patch ships as it is."""

    if not batch_moves_thread_ancestry(batch):
        return None
    core = steered_core(patch)
    if core is None:
        return None
    logger.info("resident_core threads offset=%s", (patch.get("watermark") or {}).get("event_offset"))
    return delta_batch_frame(batch, snapshot=core)


def batch_event_kinds(batch: list[tuple[int, Event]]) -> str:
    """``type[:detail]`` per distinct event of a demoted batch, sorted, comma-joined.

    The demote receipt's ``kinds=``: what the patch, turn and running-work lanes
    could not express, so the next cut is read off the log rather than out of
    ``events.jsonl``. The detail is the watchdog reconcile's ``families`` (``+``-joined,
    ``none`` for an empty list) or ``workspace.updated``'s ``change``.
    """

    kinds: set[str] = set()
    for _offset, event in batch:
        kind = str(getattr(event, "type", None) or "unknown")
        payload = event.payload if isinstance(getattr(event, "payload", None), dict) else {}
        if kind == "state.reconciled" and isinstance(payload.get("families"), list):
            kind += ":" + ("+".join(str(item) for item in payload["families"]) or "none")
            if payload.get("chat_roots"):
                kind += "+roots"
        elif isinstance(payload.get("change"), str):
            kind += ":" + payload["change"]
        kinds.add(kind.replace(" ", "_").replace(",", "_"))
    return ",".join(sorted(kinds)) or "-"


def _turn_batch_frames(
    batch: list[tuple[int, Event]],
    *,
    base_offset: int,
    accepted: frozenset[str],
    promote: frozenset[str],
    heartbeat_interval_seconds: float,
    caller: str,
) -> Iterator[dict[str, Any]]:
    """A turn batch's frames: the overlay, the overlay paired with the demote
    core, or the demote core alone.

    Declared by the whole room → the ``persona_chat_turn`` frame(s) and nothing
    else: no core, no job, no liveness (there is nothing to be live DURING).
    Declared by SOME subscriber → each overlay rides a
    :func:`fold_variants_frame` beside the demote core, the existing split; for
    a two-root batch the first envelope's core half is a heartbeat at the held
    offset, so a non-declaring subscriber is handed the core exactly once.
    Declared by nobody, not a turn batch, or an overlay that could not be read →
    the demote core, exactly today's frame.

    A running-work-only batch (:func:`batch_is_running_work_only`: terminal
    process presence, plan p10-turn §2 S3) whose WHOLE room declared
    :data:`RUNNING_WORK_SECTION_CAPABILITY` → ONE sequenced ``running_work``
    section frame and nothing else. Some or none declared, or the section could
    not be read → the demote core (no split: the section is cheap, the core is
    what the declaring subscribers are spared).
    """

    if RUNNING_WORK_SECTION_CAPABILITY in accepted and batch_is_running_work_only(batch):
        section = running_work_section_frame(batch, base_offset=base_offset)
        if section is not None:
            yield section
            return
    required = frozenset({PERSONA_CHAT_TURN_CAPABILITY})
    if batch_opens_a_chat(batch):
        required |= {PERSONA_CHAT_OPEN_CAPABILITY}
    roots = (
        batch_turn_roots(batch, opens=PERSONA_CHAT_OPEN_CAPABILITY in required)
        if required <= promote
        else None
    )
    overlays = (
        persona_chat_turn_frames(batch, roots, base_offset=base_offset, caller=caller)
        if roots
        else None
    )
    if overlays and required <= accepted:
        yield from overlays
        return
    demoted = _full_core_batch_frames(
        batch,
        base_offset=base_offset,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
        reason=BATCH_REASON_DEMOTE,
        caller=caller,
    )
    if not overlays:
        yield from demoted
        return
    for frame in demoted:
        if frame.get("type") == FRAME_HEARTBEAT:
            yield frame
            continue
        for overlay in overlays[:-1]:
            yield fold_variants_frame(
                patch=overlay,
                core=heartbeat_frame(offset=base_offset),
                required_tokens=required,
            )
        yield fold_variants_frame(patch=overlays[-1], core=frame, required_tokens=required)


def _batch_frames_with_liveness(
    batch: list[tuple[int, Event]],
    *,
    base_offset: int,
    delta_patches: bool,
    resync: bool,
    heartbeat_interval_seconds: float,
    fold_entities: Iterable[str] | None = None,
    promote_fold_entities: Iterable[str] | None = None,
    caller: str = DEFAULT_STREAM_CALLER,
) -> Iterator[dict[str, Any]]:
    accepted = normalize_fold_entities(fold_entities)
    #: What SOME subscriber can fold, when the room disagrees. ``None`` — every
    #: caller but the serve hub, and the hub itself whenever its room is
    #: homogeneous — collapses this to ``accepted``, and then the split branch
    #: below is unreachable by construction: ``required <= accepted`` and
    #: ``required <= promote`` become the same test, so the first one takes every
    #: batch the second could have. That is the whole single-subscriber
    #: no-change guarantee, and it is a property of these two lines rather than
    #: a promise kept elsewhere.
    promote = (
        accepted
        if promote_fold_entities is None
        else normalize_fold_entities(promote_fold_entities)
    )
    # Coverable is not the same as EXPRESSIBLE. A covered domain event with no
    # paired `state.patched` in the batch is coverable on its own and would ship
    # an empty `patches` list — a watermark the client advances having folded
    # nothing. The honest answer for that batch is the core: state moved and this
    # lane has no patch to say what. See `batch_carries_patch_rows` for the five
    # producer paths that reach here.
    if delta_patches and not resync and batch_carries_patch_rows(batch):
        # The SET a declaration must contain, derived once, rather than the
        # boolean asked once per candidate declaration. `batch_required_fold_
        # tokens` returning None is `batch_is_patch_coverable` returning False
        # for every declaration there is — the structurally uncovered batch —
        # and the equivalence is pinned by test rather than restated here.
        required = batch_required_fold_tokens(event for _, event in batch)
        if required is not None and required <= accepted:
            patch = patch_batch_frame(batch, base_offset=base_offset)
            # MUTATION: yield ``patch`` alone and
            # test_a_steer_re_derives_every_channel_thread_a_rebuild_carries reddens.
            yield _steered_delta_frame(batch, patch) or patch
            return
        if required is not None and required <= promote:
            # The room DISAGREES about this batch: somebody can fold it and
            # somebody cannot. Build both halves once and let the fan-out hand
            # each subscriber the one it declared for. The core here is the
            # frame the intersection rule would have sent EVERYONE, so this
            # costs the same build and saves the wire for whoever declared.
            promoted = patch_batch_frame(batch, base_offset=base_offset)
            for frame in _full_core_batch_frames(
                batch,
                base_offset=base_offset,
                heartbeat_interval_seconds=heartbeat_interval_seconds,
                reason=BATCH_REASON_DEMOTE,
                caller=caller,
            ):
                # Liveness passes through UNPAIRED and unchanged: a heartbeat
                # says the producer is alive while a core builds, which is the
                # same true sentence for every subscriber in the room and
                # carries no state either half could disagree about.
                if frame.get("type") == FRAME_HEARTBEAT:
                    yield frame
                    continue
                yield fold_variants_frame(
                    patch=promoted, core=frame, required_tokens=required
                )
            return
    if delta_patches and not resync and (not batch_carries_patch_rows(batch) or batch_opens_a_chat(batch)):
        # A batch made ONLY of chat-turn events (plan h-turn1 §2 C2), or a new
        # chat's open beside its first turn (lane h-overlay-worker). A patch row
        # reaches here only with an open the patch gate above could not fold;
        # every other patch-carrying batch took that gate first.
        yield from _turn_batch_frames(
            batch,
            base_offset=base_offset,
            accepted=accepted,
            promote=promote,
            heartbeat_interval_seconds=heartbeat_interval_seconds,
            caller=caller,
        )
        return
    # Classified HERE because this is the only place that holds all three
    # facts. `resync` is a re-baseline the client asked for; with the lane off
    # every batch is a full core by design (not a demotion); otherwise either the
    # coverage gate rejected the batch or it carried no patch row to express, and
    # a foldable update just paid for a whole snapshot — the case worth grepping
    # for. Both demote reasons bill the same `snapshot_build reason=demote`
    # receipt, which is what makes the empty-frame paths attributable at all.
    yield from _full_core_batch_frames(
        batch,
        base_offset=base_offset,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
        reason=(
            "resync"
            if resync
            else (BATCH_REASON_DEMOTE if delta_patches else "full_core")
        ),
        caller=caller,
    )
