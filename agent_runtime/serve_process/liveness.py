"""The serve's liveness wiring: the pump thread that sends the ``busy`` frame and the per-request silence
report, and ``ping``'s answer.

What the frames say and when the pump sends them is the serve feature's (``agent_runtime.serve``:
:func:`idle_hold`, :func:`busy_frame`, :func:`pump_sends`, :func:`quiet_request_frames`); this mixin hands in the
session's inflight table, lock, discussion owner and pool size and emits the result. The pump runs on its
own thread for the life of the serve (``ServeSession._start_background_workers``); ``ping`` answers with
:meth:`LivenessPump._busy_frame` (``handle_message``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.store import RING_LOG, ring, wake_on
from agent_runtime.serve import OwnerHold, busy_frame, idle_hold, pump_sends, quiet_request_frames, read_owner_hold

__layer__ = "lanes"

__all__ = ["LivenessPump"]

#: With nothing going on the pump sleeps until the event log has another line, here or at the owner, or a request
#: comes; and no longer than this, for a line nobody told of.
_REST_SECONDS = 30.0


class LivenessPump:
    """The liveness half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

    #: What the session owner said last. The pump asks it; ``ping`` answers from here and never waits for it.
    owner_hold = OwnerHold()

    def _busy_frame(self) -> dict[str, Any]:
        with self.inflight_lock:
            hold = idle_hold(self, self.owner_hold)
        return busy_frame(self.inflight, self.inflight_lock, self.discussion_owner, hold)

    def _report_quiet_requests(self, pending: list[Any]) -> None:
        """Send each quiet request's ``request_progress`` frame on that request's own sink."""

        for request, frame in quiet_request_frames(pending, pool_size=self.pool_size):
            target = request.sink if request.sink is not None else self.frames
            try:
                target.emit(frame)
            except Exception:
                # Same contract as the pump that calls this: telemetry must
                # never take down the loop it describes.
                pass

    def _stop_the_clocks(self) -> None:
        """End the background workers: those that sleep until something rings wake, and see it."""
        self.liveness_stop.set()
        ring(RING_LOG)

    def _liveness_pump(self) -> None:
        wake_on(RING_LOG, self.pump_bell)
        quiet = 0
        while True:
            # Twice: a turn is logged as begun a moment before the owner names it.
            if quiet >= 2:
                # MUTATION: never rest and test_the_resting_pump_wakes_for_a_request_and_for_the_log counts the looks.
                self.pump_bell.wait(_REST_SECONDS)
                quiet = 0
            self.pump_bell.clear()
            if self.liveness_stop.wait(self.liveness_pump_interval_seconds):
                return
            if getattr(self, "_suggestions", None) is not None:
                self._suggestions.settings_read()
            with self.inflight_lock:
                pending = list(self.inflight.values())
            announced = getattr(self, "_busy_announced", False)
            self.owner_hold = read_owner_hold(self.owner_hold)
            # MUTATION: drop owner_hold and test_a_reply_on_the_session_owner_keeps_the_busy_light_on reddens.
            if not pending and not announced and not self.owner_hold.holds:
                quiet += 1
                continue
            quiet = 0
            frame = self._busy_frame()
            # Standing subscriptions are not work: the pump's silence rule is
            # `pump_sends` (busy frames, then one idle-edge frame); `ping` still gets every count.
            send, self._busy_announced = pump_sends(frame, announced)
            if send:
                try:
                    self.frames.emit(frame)
                except Exception:
                    # Writer gone — the main loop is on its way down too.
                    return
                # And to every SOCKET client, for the identical reason the
                # comment above gives for stdout. This lane was left behind
                # when the drain path learned the same lesson: "the socket
                # client IS such a watchdog: it reads with a finite timeout
                # and reports `transport_failed` on silence" (see the
                # drain's `_broadcast_lanes(progress)`). Measured
                # 2026-08-27: an authenticated socket connection waiting on
                # a `characters list` read ZERO frames for >120s while this
                # pump was emitting `busy` the whole time — to stdout,
                # where that client could not see it.
                #
                # Best-effort and never fatal: `_broadcast_lanes` is a later
                # local of this loop, so an early tick can find it unbound,
                # and a broadcast failing must not stop the liveness the
                # launcher keys on.
                try:
                    self._broadcast_lanes(frame)
                except Exception:
                    pass
            # The per-request half: `busy` is a count, and a client waiting
            # on ONE id needs to know whether that id has started. It gets
            # the FULL pending list — it does its own stream exclusion, and
            # a subscription-only lap can still be the lap on which an
            # argv request crosses the silence budget.
            self._report_quiet_requests(pending)
