"""The delivery-state machine — begin / refund an attempt, mark_delivered, rearm,
set_dispatch_owner — and the boot sweep that re-classifies orphaned ``running``
rows (settling them through ``writes.record_completion``).
"""

from __future__ import annotations

import logging
import time
from typing import Any

from agent_runtime.running_work.dispatch.dispatch_store.db import _DB_LOCK, _emit, _owner_identity, _query, _supervised_here, _transaction, get_dispatch
from agent_runtime.running_work.dispatch.dispatch_store.models import (
    _TABLE,
    DELIVERY_DELIVERED,
    DELIVERY_DROPPED,
    DELIVERY_PENDING,
    DROP_REASON_ATTEMPT_CAP,
    MAX_DELIVERY_ATTEMPTS,
    REARM_ALREADY_DELIVERED,
    REARM_NOT_DROPPED,
    REARM_NOT_FOUND,
    REARM_OUTCOME_BY_STATE,
    REARM_REARMED,
    REARM_REQUEUED,
    STATE_RUNNING,
    STATE_UNKNOWN,
)
from agent_runtime.running_work.dispatch.dispatch_store.writes import queue_delivery, record_completion

logger = logging.getLogger(__name__)

__layer__ = "lanes"


def begin_delivery_attempt(dispatch_id: str) -> bool:
    """Count one attempt at a PENDING row's delivery turn; True when the turn may run.

    Called by the chat send queue's runner as it starts the delivery send
    (``dispatch_delivery.drain.DispatchDeliveryLane``). The counter moves HERE, on
    the start, not on success: a turn that kills the serve must still burn an
    attempt, or an input that reliably kills it would be rerun at every boot and
    never converge. A row at :data:`MAX_DELIVERY_ATTEMPTS` is dropped with
    :data:`DROP_REASON_ATTEMPT_CAP`; a row no longer pending (delivered, dropped,
    gone) answers False and is left as it is.
    """

    now_epoch = time.time()
    dropped = False
    attempts = 0
    with _DB_LOCK, _transaction() as conn:
        row = conn.execute(
            f"SELECT delivery_state, delivery_attempts FROM {_TABLE} WHERE dispatch_id=?",
            (str(dispatch_id),),
        ).fetchone()
        if row is None or row[0] != DELIVERY_PENDING:
            return False
        attempts = int(row[1] or 0)
        # MUTATION: drop this cap and test_a_poisoned_delivery_stops_at_the_cap_with_a_drop_reason reddens.
        if attempts >= MAX_DELIVERY_ATTEMPTS:
            conn.execute(
                f"""UPDATE {_TABLE} SET delivery_state=?, updated_at=?, delivery_error=?
                    WHERE dispatch_id=?""",
                (DELIVERY_DROPPED, now_epoch, DROP_REASON_ATTEMPT_CAP, str(dispatch_id)),
            )
            dropped = True
        else:
            conn.execute(
                f"""UPDATE {_TABLE} SET delivery_attempts=delivery_attempts+1, updated_at=?
                    WHERE dispatch_id=?""",
                (now_epoch, str(dispatch_id)),
            )
    if dropped:
        _emit("dispatch.dropped", dispatch_id=str(dispatch_id), reason=DROP_REASON_ATTEMPT_CAP, attempts=attempts)
        return False
    return True


def refund_delivery_attempt(dispatch_id: str) -> None:
    """Un-count the attempt a delivery turn that never ran burned.

    The sender's chat took its lease between the runner's idle check and the
    turn, so the turn answered "queued" and stays at the head of the queue.
    NOTHING failed there — racing a live operator is the system working — and
    eight unlucky races must not march a deliverable reply to ``dropped``.
    Attempts count real starts only.
    """

    with _DB_LOCK, _transaction() as conn:
        conn.execute(
            f"""UPDATE {_TABLE} SET updated_at=?, delivery_attempts=MAX(delivery_attempts-1, 0)
                WHERE dispatch_id=? AND delivery_state=?""",
            (time.time(), str(dispatch_id), DELIVERY_PENDING),
        )


def set_dispatch_owner(
    dispatch_id: str, *, owner_pid: int | None, owner_started_at: int | None,
    owner_group: int | None = None,
) -> bool:
    """Stamp a running row's owner identity: the process actually running its turn.

    A dispatch is RECORDED by the tool and then EXECUTED as a native turn by a
    supervisor of the serve (``agent_runtime/running_work/dispatch/agent_chat_dispatch/native.py``). "Is this
    dispatch still running?" is a question about the process running the turn,
    so the stamp names it: the row settles when that process is gone, which is
    exactly when the work is gone.

    Only ``running`` rows move. A completion that arrived first wins — this is
    bookkeeping, and it must never resurrect a settled row.

    ``owner_group`` is kept for rows a child-process dispatch wrote before
    2026-11-21 (review w1118a.55 D10); a native turn leads no group and passes None.
    """

    # The owner stamp IS the moment the turn starts, so it is also where the
    # queue wait ends: ``started_at`` is written here and nowhere else.
    now = time.time()
    # The stamping process is the turn's supervisor (D12, review w1118a.56).
    supervisor_pid, supervisor_started = _owner_identity()
    with _DB_LOCK, _transaction() as conn:
        cur = conn.execute(
            f"""UPDATE {_TABLE} SET owner_pid=?, owner_started_at=?, owner_group=?, updated_at=?,
                started_at=COALESCE(started_at, ?), supervisor_pid=?, supervisor_started_at=?
                WHERE dispatch_id=? AND state=?""",
            (
                int(owner_pid) if owner_pid else None,
                int(owner_started_at) if owner_started_at else None,
                int(owner_group) if owner_group else None,
                now,
                now,
                supervisor_pid,
                supervisor_started,
                str(dispatch_id),
                STATE_RUNNING,
            ),
        )
        return cur.rowcount == 1


def request_dispatch_cancel(dispatch_id: str, reason: str) -> bool:
    """Leave a durable cancel on a ``running`` row for the process supervising it.

    D1.07 (owner ruling a). The canceller holds no handle and never kills by pid;
    the supervisor's cancel watch reads the mark and stops its own turn. True
    when the row is running and now carries a mark (a first reason is kept: a
    second request does not rewrite why the first one was made).
    """

    now = time.time()
    with _DB_LOCK, _transaction() as conn:
        conn.execute(
            f"""UPDATE {_TABLE} SET cancel_requested=?, cancel_requested_at=?, updated_at=?
                WHERE dispatch_id=? AND state=? AND cancel_requested=''""",
            (str(reason or "operator_cancel")[:80], now, now, str(dispatch_id), STATE_RUNNING),
        )
        row = conn.execute(
            f"SELECT cancel_requested FROM {_TABLE} WHERE dispatch_id=? AND state=?",
            (str(dispatch_id), STATE_RUNNING),
        ).fetchone()
    return bool(row and row[0])


def ack_dispatch_cancel(dispatch_id: str) -> bool:
    """The supervising process took a durable cancel (its cancel watch); True when recorded.

    What tells a cancel a live supervisor is acting on from one nobody is left to
    honour (:func:`settle_if_cancel_unanswered`, review w1118a.55 D11).
    """

    with _DB_LOCK, _transaction() as conn:
        cur = conn.execute(
            f"""UPDATE {_TABLE} SET cancel_seen_at=?
                WHERE dispatch_id=? AND state=? AND cancel_requested != '' AND cancel_seen_at IS NULL""",
            (time.time(), str(dispatch_id), STATE_RUNNING),
        )
        return cur.rowcount == 1


def mark_delivered(dispatch_id: str) -> bool:
    """Atomically acknowledge that the sender was actually told."""

    now_epoch = time.time()
    with _DB_LOCK, _transaction() as conn:
        cur = conn.execute(
            f"""UPDATE {_TABLE} SET delivery_state=?, delivered_at=?, updated_at=?,
                   delivery_claim=NULL, delivery_claimed_at=NULL
                WHERE dispatch_id=? AND delivery_state!=?""",
            (
                DELIVERY_DELIVERED,
                now_epoch,
                now_epoch,
                str(dispatch_id),
                DELIVERY_DELIVERED,
            ),
        )
        delivered = cur.rowcount == 1
    if delivered:
        _emit("dispatch.delivered", dispatch_id=str(dispatch_id))
    return delivered


def rearm_delivery(dispatch_id: str) -> tuple[str, dict[str, Any] | None]:
    """Put a settled row's delivery back in its chat's send queue. Returns ``(outcome, row)``.

    The operator's way back from a terminal give-up. A dropped row is not a lost
    answer — the reply is still durable on the row and the sender still has not
    been told — so once the reason it was refused is FIXED (a deployed guard fix,
    a re-opened chat root), the delivery deserves another pass rather than a
    hand-written re-send.

    The re-arm is byte-for-byte the one ``record_completion`` already performs
    when a second outcome lands on a dropped row (see the ``delivery_attempts`` /
    ``delivery_error`` CASE arms there): back to ``pending``, counter to zero,
    previous give-up cleared. Both spellings must stay identical — a re-arm that
    kept the exhausted counter is re-dropped by the very next start, and the
    operator then reads a stale reason against a delivery that never got an attempt.
    A settled PENDING row answers ``requeued``: its send is (re)put in the queue,
    which converges on one already there.

    Refuses by NAME rather than silently: ``not_found``, ``already_delivered``
    (the sender was told; re-arming would deliver a second copy) and
    ``not_dropped`` (the dispatch is still running: there is nothing to deliver yet).

    Deliberately emits no EventLog row. ``dispatch.delivery_rearmed`` would be a
    new registered contract, and the registry's hash is stamped on every live
    persona instance — a migration this repair verb has no business forcing. The
    mutation is not silent regardless: the operator ran the verb and reads its
    envelope, and the delivery's turn emits the real ``dispatch.delivered`` or
    ``dispatch.dropped`` for the same row.
    """

    now_epoch = time.time()
    with _DB_LOCK, _transaction() as conn:
        row = conn.execute(
            f"SELECT delivery_state, state, sender_session_id FROM {_TABLE} WHERE dispatch_id=?",
            (str(dispatch_id),),
        ).fetchone()
        if row is None:
            return REARM_NOT_FOUND, None
        state = str(row[0] or DELIVERY_PENDING)
        outcome = REARM_OUTCOME_BY_STATE.get(state, REARM_NOT_DROPPED)
        if row[1] == STATE_RUNNING and outcome != REARM_ALREADY_DELIVERED:
            outcome = REARM_NOT_DROPPED
        if outcome == REARM_REARMED:
            conn.execute(
                f"""UPDATE {_TABLE} SET delivery_state=?, delivery_attempts=0,
                       delivery_error=NULL, delivery_claim=NULL,
                       delivery_claimed_at=NULL, updated_at=?
                    WHERE dispatch_id=? AND delivery_state=?""",
                (DELIVERY_PENDING, now_epoch, str(dispatch_id), DELIVERY_DROPPED),
            )
    # MUTATION: drop this call and test_redeliver_re_queues_a_dropped_delivery reddens.
    if outcome in (REARM_REARMED, REARM_REQUEUED):
        queue_delivery(str(dispatch_id), str(row[2] or ""))
    return outcome, get_dispatch(dispatch_id)


def restore_undelivered_dispatches() -> dict[str, int]:
    """Reclassify dispatches orphaned by a dead process, at boot.

    A row still marked ``running`` whose owner process is provably gone can
    never complete: nothing is left to run its turn or write its result. It is
    reclassified ``unknown`` — an outcome the sender is still owed, phrased
    honestly — and armed for delivery.

    Identity, not liveness: a PID that exists but whose start time differs from
    the recorded baseline is a DIFFERENT process wearing a recycled number, and
    counts as gone. A start time that cannot be READ is neither proof nor
    disproof, so the row is left alone rather than being resurrected or buried
    on a psutil hiccup.

    Restored rows carry ``restored: True`` on the completion they produce (in
    memory only — the flag is a property of THIS boot, not of the record), and
    the drain must positively prove it owns the target chat root before
    delivering one (#64484).
    """

    supervised = _supervised_here()
    rows = _query("WHERE state=?", (STATE_RUNNING,))
    restored = 0
    for row in rows:
        # NEVER answer for a dispatch this process is still supervising. Since
        # the sweep became periodic it runs beside live supervisors, and there
        # is a real window — from the child exiting to the supervisor's
        # `record_completion`, across `proc.wait()` and two pump joins — where a
        # dead PID on a running row means "about to be recorded", not "orphan".
        # Guessing there delivers "the outcome is unknown" for a dispatch that
        # COMPLETED, and the real answer landing moments later is then swallowed
        # by the delivery-turn replay dedup.
        if row.get("dispatch_id") in supervised:
            continue
        if settle_if_orphaned(row) or settle_if_cancel_unanswered(row):
            restored += 1
    return {"restored": restored, "checked": len(rows)}


def _identity_state(pid: Any, baseline: Any) -> str:
    """``"alive"`` (the pid runs under its recorded start time), ``"gone"`` (dead, or a recycled
    number), or ``"unproven"`` (no pid, no baseline, or an unreadable probe)."""

    try:
        from gateway.status import get_process_start_time

        from agent_runtime.upstream_doors import pid_exists as _pid_exists
    except Exception:  # pragma: no cover - defensive
        return "unproven"
    if not pid:
        return "unproven"
    try:
        alive = bool(_pid_exists(int(pid)))
    except Exception:
        return "unproven"
    if not alive:
        return "gone"
    if baseline is None:
        return "unproven"
    try:
        observed = get_process_start_time(int(pid))
    except Exception:
        return "unproven"
    if observed is None:
        return "unproven"
    return "alive" if int(observed) == int(baseline) else "gone"


def owner_provably_gone(row: dict[str, Any]) -> bool:
    """Whether a ``running`` row's recorded owner process is PROVABLY gone.

    Dead, or alive under a start time that differs from the recorded baseline
    (a recycled number). An unreadable probe, a missing pid or a missing
    baseline is not proof, so it answers False.
    """

    return _identity_state(row.get("owner_pid"), row.get("owner_started_at")) == "gone"


def settle_if_orphaned(row: dict[str, Any]) -> bool:
    """Settle ONE ``running`` row ``unknown`` when its owner is provably gone; True when it did.

    The sweep's per-row step, also taken at once by a Stop on a row no process
    here supervises (``agent_runtime/running_work/dispatch/agent_chat_dispatch/local.py``): its process has
    already ended, so the Stop is answered by settling what the sweep would
    settle a minute later. The CALLER owns the supervised-here guard.
    """

    if not owner_provably_gone(row):
        return False
    # The serve running the turn is gone (a restart, a crash): the turn may have
    # written a reply into the target's own thread before it went, so the copy
    # points at that thread rather than inviting the sender to duplicate work
    # that may already have been done.
    thread = row.get("target_session_id") or ""
    where = (
        f" Their reply, if they finished, is in thread {thread} "
        "(agent_chat_open with that session_id)."
        if thread
        else (
            " Check your thread with them (agent_chat_open / agent_chat_log_path)"
            " before re-sending — they may well have finished."
        )
    )
    return bool(
        record_completion(
            row["dispatch_id"],
            state=STATE_UNKNOWN,
            error=(
                "The process running this dispatch exited before recording a result, so "
                "the outcome is unknown." + where
            ),
            target_session_id=thread,
            # The sweep INFERS; it must never overwrite an outcome a supervisor
            # actually observed and recorded between the read above and here.
            only_if_running=True,
        )
    )


#: How long a durable cancel waits for a supervisor's cancel watch to take it before the
#: row is settled ``unknown`` (review w1118a.55 D11). Several of the watch's 2 s polls
#: (``agent_runtime/running_work/dispatch/agent_chat_dispatch/cancel_watch.py::CANCEL_POLL_SECONDS``; a test pins the
#: margin), so a live supervisor is never out-waited.
CANCEL_ANSWER_WINDOW_SECONDS = 10.0


def settle_if_cancel_unanswered(row: dict[str, Any], *, now: float | None = None) -> bool:
    """Settle ONE ``running`` row ``unknown`` when its Stop went unanswered; True when it did.

    The row whose pid is alive again but unprovable (a recycled number, another
    session's process) stays listed by design — burying it on a probe hiccup would
    bury a live build. A Stop on it writes a durable cancel; a live supervisor takes
    that within a poll (``ack_dispatch_cancel``). One untaken after
    :data:`CANCEL_ANSWER_WINDOW_SECONDS` has no process left to answer it: the operator
    asked and nothing answered, so the row settles ``unknown`` and nothing is signalled.
    A cross-install row is answered by the far install, never here. The CALLER owns
    the supervised-here guard.
    """

    if (
        row.get("state") != STATE_RUNNING
        or row.get("remote_install_id")
        or not row.get("cancel_requested")
        or row.get("cancel_seen_at")
    ):
        return False
    asked = row.get("cancel_requested_at")
    if not asked or (time.time() if now is None else now) - float(asked) < CANCEL_ANSWER_WINDOW_SECONDS:
        return False
    return bool(
        record_completion(
            row["dispatch_id"],
            state=STATE_UNKNOWN,
            error=(
                "Stop was asked and no process answered it, so the dispatch was cleared and "
                "its outcome is unknown. Check your thread with them before re-sending."
            ),
            target_session_id=row.get("target_session_id") or "",
            only_if_running=True,
        )
    )


def settle_unanswered_cancels(*, now: float | None = None) -> int:
    """Settle every running row whose Stop no supervisor took within its window; the count.

    One indexed read of the rows carrying a cancel (``cancel_requested_dispatches``), so it
    runs on the delivery drain's own short cadence: a Stop nobody answers clears its row
    seconds after the window, not a sweep later. Rows a supervisor in THIS process holds
    are skipped — its cancel watch answers them.
    """

    from agent_runtime.running_work.dispatch.dispatch_store.db import cancel_requested_dispatches

    supervised = _supervised_here()
    settled = 0
    for row in cancel_requested_dispatches():
        if row.get("dispatch_id") not in supervised and settle_if_cancel_unanswered(row, now=now):
            settled += 1
    return settled
