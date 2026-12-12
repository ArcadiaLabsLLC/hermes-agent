"""The delivery drain's daemon thread (background completions, the sweeps, the drain-state mirror), its
in-process liveness/status readers, and the chat send queue's lane for a finished dispatch's delivery."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from agent_runtime.running_work.dispatch import dispatch_store
from agent_runtime.chat_turn import DISPATCH_ORIGIN_KEY, ORIGIN_ARG
from agent_runtime.running_work.dispatch.dispatch_delivery.accounting import (
    _delivery_outcome,
    _drain_state_path,
    _telemetry,
    _write_drain_state,
    read_delivery_drain_state,
)
from agent_runtime.running_work.dispatch.dispatch_delivery.completions import drain_background_completions
from agent_runtime.running_work.dispatch.dispatch_delivery.forge import (
    DEFAULT_DRAIN_POLICY,
    DrainPolicy,
    announce_delivery,
    delivery_turn_args,
    dispatch_target_name,
    format_dispatch_delivery,
)
from agent_runtime.running_work.dispatch.dispatch_delivery.vocabulary import (
    DEFAULT_DRAIN_INTERVAL_SECONDS,
    DRAIN_MIRROR_HEARTBEAT_SECONDS,
    GATE_FORGE_BUSY,
    GATE_FORGE_FAILED,
    GATE_FORGE_REJECTED,
    ORPHAN_SWEEP_INTERVAL_SECONDS,
    bounce_reason,
    delivery_outcome_state,
    terminal_forge_rejections,
    transient_forge_refusals,
)

__layer__ = "lanes"

logger = logging.getLogger(__name__)


#: The live drain thread, or None. Read by the capability binding: "serve is
#: running" was only ever a PROXY for "a consumer exists", and the drain starts
#: best-effort, so a serve whose drain failed used to go on promising deliveries
#: nothing would perform.
_drain_thread: threading.Thread | None = None
#: Guards the registration/teardown pair above, so a restart and an old loop's
#: teardown cannot interleave into "registered, then immediately cleared".
_drain_lock = threading.Lock()


def delivery_drain_status() -> dict[str, Any]:
    """What the delivery drain last did and why — for ``harness status --json``.

    Three sources, in order: this process's own live telemetry, the durable
    mirror left by whichever process runs the drain, or nothing at all. The
    ``live`` flag is this process's :func:`delivery_drain_is_live` when the
    answer is in-process; from the mirror it is the WRITER's last claim, which a
    reader tempers with ``written_at``.
    """

    try:
        if delivery_drain_is_live():
            payload = _telemetry.snapshot()
            payload["live"] = True
            payload["source"] = "in_process"
            payload["pid"] = os.getpid()
            payload["written_at"] = None
            return payload
        mirror = read_delivery_drain_state()
        if isinstance(mirror, dict):
            payload = dict(mirror)
            payload["source"] = "state_file"
            payload["live"] = bool(payload.get("live"))
            return payload
    except Exception:
        logger.debug("delivery drain status unavailable", exc_info=True)
    return {"live": False, "source": "absent"}


def delivery_drain_is_live() -> bool:
    """Whether a delivery drain is actually running in THIS process.

    The honest answer to "can a background completion reach this session later",
    and the reason the mission-chat capability binding is not just a serve check.
    """

    thread = _drain_thread
    return bool(thread is not None and thread.is_alive())


# --------------------------------------------------------------------------
# a finished dispatch's delivery, as the chat send queue runs it
# --------------------------------------------------------------------------


class DispatchDeliveryLane:
    """The chat send queue's lane for a finished dispatch's delivery send (``chat_root_send_runner.EntryLane``).

    ``dispatch_store.queue_delivery`` queues the send when the row is armed; the queue's runner
    starts it once the sender's chat is idle (its lease free, no turn in flight in its journal),
    so a delivery waits behind the chat's other sends, in arrival order. This lane reads the row
    at that moment, counts the attempt on it (:func:`dispatch_store.begin_delivery_attempt`: the
    cap and its drop reason), forges the delivered block, and settles the row from the turn.
    """

    def __init__(self, policy: DrainPolicy | None = None) -> None:
        self.policy = policy or DEFAULT_DRAIN_POLICY

    def turn_args(self, entry: Any) -> dict[str, Any] | None:
        dispatch_id = _dispatch_of(entry)
        row = dispatch_store.get_dispatch(dispatch_id) if dispatch_id else None
        if row is None or row.get("state") == dispatch_store.STATE_RUNNING:
            return None
        root = entry.root_session_id
        owner = self.policy.sender_persona(root)
        if owner is None:
            # The positive ownership proof a restored row needs (#64484): no persona owns the root here.
            dispatch_store.drop_delivery(dispatch_id, reason="sender_session_unresolvable")
            return None
        if not dispatch_store.begin_delivery_attempt(dispatch_id):
            return None
        return delivery_turn_args(
            root_session_id=root,
            persona_id=owner[0],
            persona_instance_id=owner[1],
            message=format_dispatch_delivery(row),
            client_message_id=entry.client_message_id,
            dispatch_id=dispatch_id,
            notify_operator=bool(row.get("notify_operator")),
            # "not_delivered" for a message that never ran, typed rather than
            # left to the error's words (RT-DELIVERY-BLOCK-SAYS-A-MESSAGE-NEVER-RAN-AS-A-TYPED-FIELD).
            state=delivery_outcome_state(row),
            # RT-DELIVERY-MARKER-NO-TARGET-SESSION: the thread the
            # delivered row's "Open thread" opens, typed, not in prose.
            target_session_id=str(row.get("target_session_id") or ""),
            target_name=dispatch_target_name(row),
        )

    def lost_race(self, entry: Any) -> None:
        dispatch_id = _dispatch_of(entry)
        dispatch_store.refund_delivery_attempt(dispatch_id)
        _telemetry.record_bounce(_dispatch_event_key(dispatch_id), GATE_FORGE_BUSY, "", root=entry.root_session_id)

    def settled(self, entry: Any, exit_code: int, payload: dict[str, Any] | None) -> bool:
        dispatch_id, root = _dispatch_of(entry), entry.root_session_id
        owner = self.policy.sender_persona(root) or ("", "")
        # The delivery row is durable once the turn returns, failed or not; the readers re-ask either way.
        announce_delivery(root, owner[1], dispatch_id)
        event_key = _dispatch_event_key(dispatch_id)
        if exit_code == 0 and bool((payload or {}).get("ok")):
            dispatch_store.mark_delivered(dispatch_id)
            reason, visibility_detail = _delivery_outcome(payload)
            _telemetry.record_bounce(event_key, reason, visibility_detail, root=root)
            return True
        error_kind = str((payload or {}).get("error_kind") or "")
        # A DETERMINISTIC guard verdict is terminal on the FIRST occurrence: the reply stays durable on
        # the row, the real reason lands in ``delivery_error`` where the Activity panel renders it, and
        # ``harness mission-chat dispatch redeliver <id>`` re-queues it once the verdict's cause is fixed.
        if error_kind in terminal_forge_rejections():
            dispatch_store.drop_delivery(
                dispatch_id, reason=f"{dispatch_store.DROP_REASON_FORGE_REJECTED}:{error_kind}"
            )
            _telemetry.record_bounce(event_key, bounce_reason(GATE_FORGE_REJECTED, error_kind), "", root=root)
            return True
        if error_kind in transient_forge_refusals():
            # The root was busy after all (another serve's turn, this delivery's own in flight): not a
            # failure, so the attempt is refunded and the send waits its turn again.
            self.lost_race(entry)
            return False
        detail = "" if payload is not None else "the turn raised"
        failed = bounce_reason(GATE_FORGE_FAILED, error_kind or ("exception" if payload is None else "unknown"))
        _telemetry.record_bounce(event_key, failed, detail, root=root)
        # Retried by the queue until begin_delivery_attempt's cap drops it; a row that left
        # ``pending`` meanwhile (delivered or dropped elsewhere) ends the entry at its next start.
        return False


def _dispatch_of(entry: Any) -> str:
    return str((entry.args.get(ORIGIN_ARG) or {}).get(DISPATCH_ORIGIN_KEY) or "")


def _dispatch_event_key(dispatch_id: str) -> str:
    """The dispatch lane's event identity, so a bounced dispatch and a bounced queue completion
    read out of the same vocabulary."""

    return f"dispatch:{dispatch_id}"


def sweep_orphaned_dispatches() -> int:
    """Settle dispatches whose executing process is provably gone. Returns the count.

    Runs on the drain's own cadence, not only at boot. Boot-only was a real gap:
    a serve process can stay up for days, so a dispatch whose child died at 09:00
    stayed ``running`` — in the operator's HUD and in the sender's mental model —
    until the next restart. The sender was owed "the outcome is unknown" within a
    minute of it becoming true, not within a week.

    Identity-verified through the store's own sweep, which treats an unreadable
    start-time probe as absence of proof rather than as death.
    """

    try:
        return int((dispatch_store.restore_undelivered_dispatches() or {}).get("restored") or 0)
    except Exception:  # pragma: no cover - a sweep must never kill the drain
        logger.debug("dispatch orphan sweep failed", exc_info=True)
        return 0


def sweep_unanswered_cancels() -> int:
    """Settle the rows whose Stop no supervisor took within its window (review w1118a.55 D11). Never raises.

    On the delivery cadence, not the orphan sweep's: it is one indexed read of the rows
    that carry a cancel, and the operator who pressed Stop is watching the row.
    """

    try:
        return int(dispatch_store.settle_unanswered_cancels() or 0)
    except Exception:  # pragma: no cover - a sweep must never kill the drain
        logger.debug("unanswered cancel sweep failed", exc_info=True)
        return 0


def sweep_skill_lends() -> int:
    """Drop the ``skill_lends`` records of children that are gone (p10-work S2); the count. Never raises."""

    from agent_runtime.agents import sweep
    from agent_runtime.agents import child_registered

    try:
        return sweep(child_registered)
    except Exception:  # pragma: no cover - a sweep must never kill the drain
        logger.debug("skill lend sweep failed", exc_info=True)
        return 0


def start_delivery_drain(
    *,
    stop_event: threading.Event,
    interval_seconds: float = DEFAULT_DRAIN_INTERVAL_SECONDS,
    policy: DrainPolicy | None = None,
) -> threading.Thread:
    """Run the drain on a daemon thread until *stop_event* is set.

    Daemon by contract: this loop must never be the reason a process cannot
    exit. Everything it would have done is durable, so the next boot picks it up
    — which is the same guarantee the restore-on-boot sweep provides.
    """

    # A — resolved ONCE, here, and captured by the loop closure below. Never
    # per pass: a persona turn flips HERMES_HOME process-globally while it runs
    # in THIS process, and an ambient mid-pass resolution would scatter the
    # mirror across whichever profile happened to be mid-turn.
    mirror_path = _drain_state_path()
    _telemetry.mark_started()  # A

    def _loop() -> None:
        global _drain_thread
        next_sweep = 0.0
        mirror_written_at = 0.0  # A — 0.0 makes the first pass write the file
        try:
            while not stop_event.wait(interval_seconds):
                revision_before = _telemetry.outcome_revision  # A
                try:
                    # MUTATION: drop this pass and test_the_drain_thread_still_delivers_background_completions_and_keeps_async_sends_accepted reddens.
                    drain_background_completions(policy=policy)
                except Exception:  # pragma: no cover
                    logger.debug("background completion pass failed", exc_info=True)
                sweep_unanswered_cancels()
                # The orphan sweep runs on its own, slower cadence: it walks
                # every running row and probes PIDs, which is far too expensive
                # for the 5s delivery loop and far too rare for boot-only.
                now = time.monotonic()
                if now >= next_sweep:
                    next_sweep = now + ORPHAN_SWEEP_INTERVAL_SECONDS
                    sweep_orphaned_dispatches()
                    sweep_skill_lends()
                # A — the cross-process mirror. Written when this pass changed
                # an outcome row, or once a heartbeat has elapsed. An idle serve
                # therefore touches the file once a minute and no more; a pass
                # that did nothing writes nothing.
                wall = time.time()
                if (
                    _telemetry.outcome_revision != revision_before
                    or (wall - mirror_written_at) >= DRAIN_MIRROR_HEARTBEAT_SECONDS
                ):
                    if _write_drain_state(mirror_path, live=True):
                        mirror_written_at = wall
        finally:
            # A — a dead drain must be legible from the file too, or a reader
            # cannot tell "no consumer" from "the mirror is simply old".
            _write_drain_state(mirror_path, live=False)
            # The capability binding reads this. A drain that died must stop the
            # runtime promising deliveries it can no longer make — the same
            # honesty rule that made the binding conditional in the first place.
            #
            # Cleared ONLY when this loop is still the registered drain. An
            # unconditional clear let an old loop's teardown null a drain that
            # had already been restarted, after which `delivery_drain_is_live()`
            # answered False forever and every dispatch was refused by a runtime
            # perfectly able to deliver.
            with _drain_lock:
                if _drain_thread is threading.current_thread():
                    _drain_thread = None

    thread = threading.Thread(
        target=_loop, name="harness-serve-dispatch-delivery", daemon=True
    )
    global _drain_thread
    with _drain_lock:
        _drain_thread = thread
    thread.start()
    return thread
