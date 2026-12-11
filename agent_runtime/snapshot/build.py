"""``build_snapshot`` — consult the persisted core, coalesce concurrent builds,
build, persist.
"""

from __future__ import annotations

import copy

from agent_runtime import snapshot_build_ledger
from agent_runtime.turn_activity import turn_overlap_watch
from agent_runtime.core_cache import decision as cache_decision
from agent_runtime.core_cache import lane as cache_lane
from agent_runtime.core_cache import persist as cache_persist
from agent_runtime.core_cache import read as cache_read
from agent_runtime.core_cache import shadow as cache_shadow
from agent_runtime.core_cache import write_queue as cache_write_queue
from agent_runtime.core_cache.vocabulary import CORE_SOURCE_REBUILT
from agent_runtime.resolution import runtime_resolution_scope

from agent_runtime.snapshot.receipts import (
    BUILD_ROLE_CACHE,
    BUILD_ROLE_LED,
    BUILD_ROLE_RODE,
    BUILD_ROLE_SHARED_NEXT,
    _BUILD_COALESCE,
    _build_coalesce_state,
)
from agent_runtime.snapshot.build_log import (
    _build_caller,
    _build_reason,
    _log_snapshot_build_core,
    _log_snapshot_build_shadow,
    _record_build_info,
)
from agent_runtime.snapshot.sections import _build_snapshot_in_runtime_scope
from agent_runtime.snapshot.details import persona_session_db_scope
from agent_runtime.persona_templates.rows import _maybe_reconcile_profile_personas

__layer__ = "lanes"

__all__ = [
    "_build_injected",
    "_build_snapshot_uncoalesced",
    "_join_or_lead",
    "_lead_build",
    "_release_coalescer",
    "_serve_cached",
    "_shadow_build",
    "build_in_flight",
    "build_snapshot",
]


def build_snapshot(
    agent_store=None,
    event_log=None,
    *,
    accept_inflight: bool = False,
    build_info: dict | None = None,
) -> dict:
    """Build the read-model core, coalescing concurrent builds (see above).

    ``accept_inflight`` opts a caller into sharing the build that is ALREADY
    running rather than waiting for the next one. It is not a freshness
    shortcut and must only be used where the payload carries its own
    watermark and the consumer replays everything after it — the stream
    hydrate is the one such caller (``agent_runtime.stream.hydrate_frame``):
    its ``watermark.event_offset`` comes from the snapshot itself and the
    stream loop tails events from exactly that offset, so a core built one
    build-duration earlier loses no event, it only delays it to the first
    delta frame. Without this opt-in, a background prewarm build and the
    hydrate that arrives moments later would cost TWO sequential builds
    (strict coalescing makes the second caller wait for the first AND then
    lead its own) — worse than no prewarm at all.

    ``build_info`` is one dict used in both directions, and the asymmetry is the
    point. IN: the caller may pre-seed ``{"caller": "hub"|"cli"|"prewarm"|…}``,
    the one fact the builder cannot derive. OUT: the builder fills ``role``
    (:data:`BUILD_ROLE_LED` / :data:`BUILD_ROLE_RODE` /
    :data:`BUILD_ROLE_SHARED_NEXT`), ``caller``, ``generation`` and ``build_ms``,
    so the caller can say which of those three things happened to IT rather than
    logging a wait that reads like a build. Pure out-param otherwise: the return
    value and the coalesce behaviour are untouched by its presence, and a caller
    that passes nothing gets today's function exactly.

    **The persisted core (EG-3.1).** On the default-store path, while this
    process has not yet completed a build of its own, the ~20 s reconstruction is
    replaced by VALIDATION: :func:`agent_runtime.core_cache.first_core` stats
    every build input and, when nothing moved since the persisted core was
    written, hands that core back labeled ``core_source=cache``. Every
    successful default-store build writes the core back. Callers see the same
    shape either way; ``build_info["role"]`` says which happened
    (:data:`BUILD_ROLE_CACHE`).
    """

    caller = _build_caller(build_info)
    custom_stores = any(value is not None for value in (agent_store, event_log))
    if custom_stores:
        return _build_injected(agent_store, event_log, caller, build_info)
    # Profile discovery is a bounded write-side admission step, not a projection
    # guessed by Launcher. Run it before the persisted-core fingerprint so a
    # newly promoted Persona invalidates that cache in this very request.
    # Injected-store builds above remain read-only fixture projections.
    _maybe_reconcile_profile_personas()
    # The persisted core is consulted BEFORE the coalescer, deliberately. A
    # fingerprint check is ~50 ms of stat work with no shared state; putting it
    # behind the build lock would serialize the cheap answer behind whatever
    # expensive build happens to be running, which is the opposite of the point.
    decision = cache_decision.consult(caller=caller)
    if decision.core is not None:
        return _serve_cached(decision.core, caller, build_info)
    payload, generation = _join_or_lead(accept_inflight, caller, build_info)
    if payload is not None:
        return payload
    return _lead_build(decision, caller, generation, build_info, accept_inflight=accept_inflight)


def _build_injected(agent_store, event_log, caller: str, build_info: dict | None) -> dict:
    """An injected-store build: its own fixtures, never the coalescer, no receipt line."""

    # Injected stores (tests, doctors) must observe exactly their own
    # fixtures — never a coalesced result built from the default stores.
    injected = _build_snapshot_uncoalesced(
        agent_store=agent_store,
        event_log=event_log,
    )
    # An injected-store build leads its own by definition (it never touched
    # the coalescer), so the role is honest — but it has no generation in
    # the default path's sequence and it emits no receipt line: see
    # ``_log_snapshot_build_core`` for why a fixture must not print one.
    _record_build_info(
        build_info,
        role=BUILD_ROLE_LED,
        caller=caller,
        generation=None,
        snapshot=injected,
    )
    return injected


def _serve_cached(cached: dict, caller: str, build_info: dict | None) -> dict:
    """A validated persisted core, served — and shadow-validated once per process."""

    _record_build_info(
        build_info,
        role=BUILD_ROLE_CACHE,
        caller=caller,
        generation=None,
        snapshot=cached,
    )
    # The shadow-validation window (EG-3.1): a cache-hit boot also runs the
    # full build in the background and compares field-for-field, so an
    # input-closure gap surfaces as a receipt in the field instead of a
    # silently stale canvas. At most once per process, on a daemon thread,
    # and it is marked as a shadow so completing it does not close the lane.
    cache_shadow.maybe_start_shadow_validation(
        cached,
        caller=caller,
        build=lambda: _shadow_build(caller),
    )
    return cached


def _shadow_build(caller: str) -> dict:
    """The shadow validation's full build: through the executor (ruling R3), with a receipt.

    It is the most expensive build of a cache-hit boot, and until this receipt it
    was the one no line named.
    """

    from agent_runtime.snapshot_worker.executor import execute_build

    with turn_overlap_watch() as overlap:
        execution = execute_build()
    _log_snapshot_build_shadow(
        caller=caller,
        snapshot=execution.core,
        executor=execution.executor,
        turns=overlap.receipt_value(),
        worker_pid=execution.worker_pid,
    )
    return execution.core


def build_in_flight() -> bool:
    """Whether a default-store build is running now: the rebuild a saved core
    painted at launch stands in front of (``resident_core.read``)."""

    with _BUILD_COALESCE:
        return bool(_build_coalesce_state["running"])


def _join_or_lead(accept_inflight: bool, caller: str, build_info: dict | None) -> tuple[dict | None, int]:
    """Wait on the coalescer: ``(payload, generation)`` when another build's result
    satisfies this caller, ``(None, generation)`` when this caller must LEAD."""

    state = _build_coalesce_state
    with _BUILD_COALESCE:
        # The first build STARTED at/after arrival is the one that satisfies
        # this caller; an in-flight build began earlier and may miss writes
        # this caller has already observed. ``accept_inflight`` callers opt out
        # of that guarantee (see the docstring) and join the running build —
        # only the RUNNING one: while ``running`` is true ``done`` is strictly
        # behind ``started``, so this can never hand back a finished build's
        # leftover result.
        rode_inflight = bool(accept_inflight and state["running"])
        target = state["started"] + (0 if rode_inflight else 1)
        while True:
            from agent_runtime.request_control import raise_if_request_cancelled
            raise_if_request_cancelled()
            if state["done"] >= target and state["result"] is not None:
                if state["waiters"] == 0:
                    # The last rider takes the release's own copy: nobody else
                    # will read it, so a second deep copy of a ~1 MB core only
                    # delayed this answer (row RT-FU-EVERY-AGENT-LIST-BUILD-
                    # WAITS-FOR-ITS-CACHE-COPY-TO-REACH-THE-DISK).
                    # MUTATION: deep-copy here too and
                    # test_the_last_rider_takes_the_release_copy_without_a_second reddens.
                    payload = state["result"]
                    state["result"] = None
                else:
                    payload = copy.deepcopy(state["result"])
                # Two different things end here and they are NOT the same
                # attribution: a caller that opted into the build already
                # running (``rode``) and a caller that waited for a build
                # started after it arrived and got somebody else's copy of it
                # (``shared_next``). ``rode_inflight`` is read at ARRIVAL, above,
                # because by now the build it named has finished and the state
                # can no longer answer which one this caller asked for.
                _record_build_info(
                    build_info,
                    role=BUILD_ROLE_RODE if rode_inflight else BUILD_ROLE_SHARED_NEXT,
                    caller=caller,
                    generation=target,
                    snapshot=payload,
                )
                return payload, target
            if not state["running"]:
                state["running"] = True
                state["started"] += 1
                return None, state["started"]
            state["waiters"] += 1
            _BUILD_COALESCE.wait(timeout=0.1)
            state["waiters"] -= 1


def _lead_build(
    decision, caller: str, generation: int, build_info: dict | None, *, accept_inflight: bool = False
) -> dict:
    """The LEADER's build, standing aside for a live chat turn first and at every
    yield point inside it (``agent_runtime.snapshot_turn_yield``; the stream
    hydrate, ``accept_inflight``, is exempt)."""

    from agent_runtime.snapshot_turn_yield import build_yield_scope, log_build_yield

    with build_yield_scope(enabled=not accept_inflight) as standing_aside:
        if standing_aside is not None:
            standing_aside.stand_aside()
        try:
            return _lead_build_now(decision, caller, generation, build_info)
        finally:
            log_build_yield(standing_aside, caller=caller, generation=generation)


def _lead_build_now(decision, caller: str, generation: int, build_info: dict | None) -> dict:
    """The LEADER's build: pre-build key, build, label, receipt, write-back, notify."""

    state = _build_coalesce_state
    result = None
    # Stage 4 attribution (chat-turn latency): the LEADER's span, on the same
    # monotonic clock a chat turn anchors on, so "did a build overlap this
    # turn?" is a counted fact instead of a log correlation. Only the leader —
    # a rider paid a wait, not a build, and recording both would double every
    # coalesced build. See ``agent_runtime.snapshot_build_ledger``.
    build_span = snapshot_build_ledger.begin_build()
    try:
        # PRE-build, deliberately: a stat set taken after the build would absorb
        # any write that landed while the build ran, and the next process would
        # then serve a core missing that write as authoritative. See
        # ``core_cache.write_back``'s docstring for the full direction argument.
        #
        # ``pre_build_fingerprint`` rather than a second ``build_input_fingerprint``
        # call: this leader's own consult walked the same store milliseconds ago,
        # and reusing that key stays on the safe side of the direction above (an
        # OLDER key can only cost the next process a rebuild). It falls through to
        # a full walk whenever no consult stands — a cold store, a disarmed lane,
        # or a persisted pair that moved since.
        pre_build_fingerprint = cache_lane.pre_build_fingerprint()
        # The build itself is the one step that may run in the resident snapshot
        # worker (plan snapshot-offproc S2); everything around it stays here.
        from agent_runtime.snapshot_worker.executor import execute_build

        with turn_overlap_watch() as overlap:
            execution = execute_build()
        result = execution.core
        if decision.demoted:
            # A persisted core WAS available and was rejected, so this core has a
            # provenance question to answer: it is the rebuild that replaced it.
            # A build with no persisted core to decide between stamps nothing —
            # see ``core_cache.label_core`` for why that keeps the goldens still.
            cache_read.label_core(
                result, source=CORE_SOURCE_REBUILT, stale=False
            )
        _record_build_info(
            build_info,
            role=BUILD_ROLE_LED,
            caller=caller,
            generation=generation,
            snapshot=result,
        )
        # The build's OWN line, on the thread that paid for it, before the
        # waiters are notified below — so the receipt for a build always
        # precedes the wait lines of the callers that rode it, in the order an
        # operator reads the log. A build that raised logs nothing: there is no
        # envelope to read the cost off, and the exception is the receipt.
        _log_snapshot_build_core(
            caller=caller,
            generation=generation,
            snapshot=result,
            reason=_build_reason(build_info),
            executor=execution.executor,
            turns=overlap.receipt_value(),
            worker_pid=execution.worker_pid,
        )
        # EG-3.1's write half: EVERY successful default-store build persists the
        # core it just produced, plus the sidecar that says which inputs it was
        # built from. Not only boot builds — a process that built once and never
        # wrote back would leave the NEXT process paying the full 20 s for state
        # this one already has in hand, which is how ``snapshot.json`` came to be
        # two days stale on the live store.
        #
        # Best effort by contract (a failed write logs and changes nothing here),
        # and it happens AFTER the receipt so the build's own line is never
        # delayed behind an I/O stall. Its landing is OFF this path: the key and
        # the IC-2 restat are taken here, now, and the writer thread serializes
        # and lands the generation while the waiters are already released (row
        # RT-FU-EVERY-AGENT-LIST-BUILD-WAITS-FOR-ITS-CACHE-COPY-TO-REACH-THE-DISK).
        # MUTATION: call cache_persist.write_back here and
        # test_a_led_build_answers_before_its_cache_copy_lands reddens.
        cache_write_queue.write_back_off_path(result, fingerprint=pre_build_fingerprint)
        # The process now owns its own truth: the cache lane closes, and every
        # later build in this process is an ordinary build.
        cache_lane.note_full_build_completed()
        return result
    finally:
        # Recorded even when the build RAISED: it occupied this process for the
        # span either way, and a turn that overlapped it paid the same price.
        snapshot_build_ledger.end_build(build_span)
        _release_coalescer(state, result, generation)


def _release_coalescer(state: dict, result: dict | None, generation: int) -> None:
    """The leader's exit: mark the build done and hand waiters a copy (or nothing)."""

    with _BUILD_COALESCE:
        state["running"] = False
        if result is not None:
            state["done"] = generation
            state["result"] = None
            if state["waiters"]:
                try:
                    state["result"] = copy.deepcopy(result)
                except Exception:
                    # Uncopyable core: waiters fall back to building
                    # their own — never raise from finally (it would
                    # replace the builder's own return value).
                    state["result"] = None
        _BUILD_COALESCE.notify_all()


def _build_snapshot_uncoalesced(
    agent_store=None,
    event_log=None,
) -> dict:
    # The chat SessionDB is acquired HERE, by the build's outermost frame, so
    # that one owner opens it and the same owner closes it (MCF-27). It sits
    # INSIDE ``runtime_resolution_scope`` because the acquisition resolves its
    # scope from the runtime this build resolved, exactly as it did when the
    # binding lived in the section below. The provider-probe scope answers each
    # read-only credential probe once per auth-store revision for this build
    # (D1.05 CF-3).
    from agent_runtime.providers.probes import provider_probe_build_scope

    with runtime_resolution_scope(), persona_session_db_scope() as session_db, provider_probe_build_scope():
        return _build_snapshot_in_runtime_scope(
            agent_store=agent_store,
            event_log=event_log,
            session_db=session_db,
        )
