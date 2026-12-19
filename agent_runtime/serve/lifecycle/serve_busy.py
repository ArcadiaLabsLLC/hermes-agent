"""What the serve says about its own load: the ``busy`` frame, when the liveness pump announces it, and the
per-request ``request_progress`` frame for a request that has gone quiet.

The serve session's liveness thread is wiring: it hands in its inflight table, lock, discussion owner and
pool size, and emits what this module decides. ``ping`` answers
with :func:`busy_frame`.
"""

from __future__ import annotations

import time
from typing import Any, Iterable, Mapping

from agent_runtime.serve.lifecycle.serve_idle import native_pending_count

__layer__ = "lanes"

__all__ = ["REQUEST_SILENCE_SECONDS", "announces_busy", "busy_frame", "pump_sends", "quiet_request_frames"]

#: How long ONE request may produce nothing before the loop describes it, on
#: the lane that asked, as ``{"id":…,"event":"request_progress","state":…}``.
#:
#: An argv request's first frame is written by its HANDLER, so until then a
#: request queued behind a full pool, one whose handler is merely slow, and one
#: whose handler has wedged are the same silence on the wire. Measured
#: 2026-08-27: a ``characters list --json`` on an authenticated socket read ZERO
#: frames for >120s while the same serve answered a later connection's identical
#: argv in ~6s — and the client could not tell which of the three it had.
#:
#: The budget is deliberately longer than any healthy read (``status`` and
#: ``snapshot`` are the launcher's cadence polls and a warm ``snapshot`` is
#: ~7s), so the normal path pays no extra frames at all and only a request that
#: has genuinely gone quiet is described.
#:
#: Read from the module at call time on purpose — a test lowers it, the same
#: seam ``_DRAIN_EXIT_DEADLINE_SECONDS`` uses.
REQUEST_SILENCE_SECONDS = 15.0


def busy_frame(inflight: Mapping[Any, Any], inflight_lock: Any, discussion_owner: Any, hold: Any = None) -> dict[str, Any]:
    """The ``busy`` frame for one serve's inflight table and discussion owner. ``held_by`` is the serve's one
    idle answer (``serve_idle.idle_hold``, read by the caller under the admission lock): the hold word, or
    ``None`` when nothing holds the serve, the same answer a restart ``--if-idle`` gets."""
    with inflight_lock:
        pending = len(inflight)
        chat_turns = sum(1 for item in inflight.values() if item.is_chat_turn)
        long_runs = sum(1 for item in inflight.values() if item.is_long_run)
    # ``long_runs`` and ``work`` are ADDITIVE.
    # ``chat_turns`` and ``pending`` keep their exact meanings and their
    # exact names because the launcher decodes them by those names
    # (`mission_control_serve_session_io.dart`, the `busy` case →
    # `MissionServeBusySignal.chatTurns`), and a supervisor that learned to
    # read a renamed key would be a supervisor that stopped reading the old
    # one mid-upgrade.
    #
    # ``work`` is the in-flight requests plus the native discussions: the
    # number that goes back to zero on an idle service, and what the
    # liveness pump keys on.
    discussions = native_pending_count(discussion_owner)
    return {
        "event": "busy",
        "chat_turns": chat_turns,
        "long_runs": long_runs,
        "pending": pending,
        "work": pending + discussions,
        "discussions": discussions,
        "held_by": None if hold is None else getattr(hold, "value", hold),
    }


def announces_busy(frame: Mapping[str, Any]) -> bool:
    """Whether the liveness pump sends this ``busy`` frame unasked.

    STANDING SUBSCRIPTIONS ARE NOT WORK. `harness stream` never ends by design,
    so an attached launcher keeps two of them in `inflight` for the life of the
    attachment — and a pump that only ever asked "is anything pending?"
    announced `busy` every 5s to a runtime that was doing NOTHING (measured
    2026-09-05: `chat_turns: 0, long_runs: 0, pending: 2`, forever).
    `ping` is untouched — a supervisor that ASKS still gets every count,
    because silence is the pump's rule, not the frame's.
    """
    return frame["work"] > 0 or frame.get("held_by") is not None


def pump_sends(frame: Mapping[str, Any], announced: bool) -> tuple[bool, bool]:
    """``(send, announced)`` for one pump tick: every busy frame is sent, and so is the FIRST frame after them
    that is no longer busy (``work: 0``, ``held_by: null``): the idle edge, sent once, so a watcher's busy light
    goes out at once instead of timing out. ``announced`` is whether the last sent frame was busy."""
    busy = announces_busy(frame)
    # MUTATION: answer (busy, busy) and test_the_idle_edge_is_one_work_zero_frame reddens (no edge frame).
    return busy or announced, busy


def quiet_request_frames(pending: Iterable[Any], *, pool_size: int) -> list[tuple[Any, dict[str, Any]]]:
    """Every request that has gone quiet, with the ``request_progress`` frame that describes it.

    ``busy`` says the SERVICE is alive and carries a count. It cannot answer the
    question a waiting client actually has, which is about ONE request: has mine
    started, or is it behind the pool? This does, by id; the caller sends each
    frame on that request's own sink, so the answer arrives on the connection
    that is waiting for it rather than on stdout, where a socket client cannot
    see it. Stamps each described request's ``progress_monotonic``.
    """
    pending = list(pending)
    budget = max(0.0, float(REQUEST_SILENCE_SECONDS))
    now = time.monotonic()
    depth = len(pending)
    reports: list[tuple[Any, dict[str, Any]]] = []
    for request in pending:
        waited = now - request.submitted_monotonic
        if waited < budget:
            continue
        last = request.progress_monotonic
        if last is not None and (now - last) < budget:
            continue
        request.progress_monotonic = now
        started = request.started_monotonic
        frame = {
            "id": request.rid,
            "event": "request_progress",
            # The one field that matters. "queued" means no handler code
            # has run, so nothing has been mutated and a retry is free;
            # "running" means side effects may already have landed.
            "state": "running" if started is not None else "queued",
            "waited_ms": int(waited * 1000),
            "running_ms": (
                0 if started is None else int((now - started) * 1000)
            ),
            "pending": depth,
            "pool_size": pool_size,
        }
        reports.append((request, frame))
    return reports
