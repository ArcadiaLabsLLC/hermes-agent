"""The workers a serve runs beside its request lanes, started after ``ready`` and joined at its end.

The liveness pump, the settle pusher and the build tick run on every serve. The owner workers (dispatch delivery,
the realm re-key ticker, the Work engine, the busy-root send queue, the Lens poller, forge and
ingress) run only on the serve that owns its store root: a second delivery drain over one store is
two processes forging into one thread (2026-09-26: pid 22388, a non-owner stdio child, ran 5,401
passes beside the owner). Every worker stops on ``liveness_stop``, before ``shutdown``, so none can
forge a turn into a process on its way down. A worker that cannot start leaves its lane waiting for
the next serve and the serve runs on (:func:`~agent_runtime.serve_process.boot_steps.start_or_warn`).
"""

from __future__ import annotations

import threading
import time
from typing import Any

from agent_runtime.serve_process.boot_steps import start_or_warn
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["BackgroundWorkers"]

#: How long a serve's end waits, in all, for its background workers to finish (``_stop_background_workers``).
_WORKER_JOIN_SECONDS = 3.0


def _start_lens_workers(stop: threading.Event) -> None:
    """One watcher writes the home's Lens store (L1), the forge gives owed Episodes their turn (L2),
    and the ingress listener is armed, bound only while a route exists (L3)."""

    def _poller() -> None:
        from agent_runtime.lens import listener_bound_since, start_lens_poller

        start_lens_poller(stop_event=stop, push_bound_since=listener_bound_since)

    def _forge() -> None:
        from agent_runtime.lens import start_lens_forge

        start_lens_forge(stop_event=stop)

    def _ingress() -> None:
        from agent_runtime.lens import start_lens_ingress

        start_lens_ingress(stop_event=stop)

    start_or_warn(_poller, "lens poller did not start")
    start_or_warn(_forge, "lens forge did not start")
    start_or_warn(_ingress, "lens ingress did not start")


class BackgroundWorkers:
    """The worker half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

    def _start_background_workers(self) -> None:
        from agent_runtime.chat_turn import install_persona_prewarm, request_persona_prewarm

        # A send's prewarm (an agent's first message readies it) is the warmup's, wired here, not imported by
        # the engine.
        install_persona_prewarm(request_persona_prewarm)
        self.liveness_stop = threading.Event()
        start_serve_thread(self._liveness_pump, name="harness-serve-liveness")
        # Resumes any pending settle a previous serve left on disk; stops with the liveness pump.
        self._start_settle_pusher()
        self._start_build_tick()
        if self._another_serve_owns_this_root():
            # Its completions are durable and the owner's drain delivers them. A lock that could not
            # be TAKEN for another reason (``error:*``) proves no owner exists, so that serve drains.
            self._service_log({
                "event": "dispatch_delivery_drain_skipped",
                "boot_id": self.boot_id,
                "reason": "not_socket_owner",
                "owner_pid": self.socket_block.get("pid"),
            })
        else:
            self._start_owner_workers()
        if self.discussion_owner is not None:
            # Independent lifecycle: a failure in another delivery consumer does not disable room
            # execution, and the room reports accepting=False if its own worker could not start.
            start_or_warn(self.discussion_owner.start, "discussion worker did not start")
        self._start_default_model_reconcile()

    def _start_build_tick(self) -> None:
        """The build tick (stall-fail, ``build.ended``), on every serve as the build scan is; stops with the
        liveness pump and is joined at the serve's end, so it never outlives this serve."""

        def _tick() -> Any:
            from agent_runtime.running_work import start_build_tick

            return start_build_tick(stop_event=self.liveness_stop)

        self.build_tick_thread = start_or_warn(
            _tick, "build tick did not start; stalled builds are not ended until the next serve")

    def _start_owner_workers(self) -> None:
        """The workers only the store's owner runs, in order (the Work executor before the queued-send
        runner, whose settles it hears)."""

        stop, home = self.liveness_stop, self.serve_request_home

        def _delivery_drain() -> Any:
            from agent_runtime.running_work import start_delivery_drain

            # Durable delegation completions are restored by upstream's ProcessRegistry constructor.
            self.delivery_drain_thread = start_delivery_drain(stop_event=stop)

        def _rekey_ticker() -> None:
            from agent_runtime.realms import start_rekey_ticker

            self.rekey_ticker_thread = start_rekey_ticker(stop_event=stop, home=home)

        def _work_engine() -> None:
            from agent_runtime.serve_process.queued_turns import start_serve_work_engine

            start_serve_work_engine(self)

        def _queued_send_runner() -> Any:
            from agent_runtime.chat_turn import start_queued_send_runner
            from agent_runtime.serve_process.queued_turns import queued_turn_runner_policy

            return start_queued_send_runner(stop_event=stop, home=home, policy=queued_turn_runner_policy(self))

        start_or_warn(_delivery_drain, "dispatch delivery drain did not start; "
                                       "agent_chat_send will be refused for this serve")
        start_or_warn(_rekey_ticker, "realm re-key ticker did not start; an owed re-key waits for the next serve start")
        start_or_warn(_work_engine, "work engine did not start; a claim is refused door_unbound until the next serve")
        self.queued_send_runner = start_or_warn(
            _queued_send_runner,
            "queued-send runner did not start; sends queued behind a busy root wait for the next serve")
        _start_lens_workers(stop)

    def _stop_background_workers(self, timeout: float = _WORKER_JOIN_SECONDS) -> None:
        """Set ``liveness_stop``, wake the workers that sleep on their own event, and join them, bounded.

        The settle pusher sleeps on ``settle_wake`` and the queued-send dispatcher on the runner's wake, so
        ``liveness_stop`` alone ended them only at their next tick, after the serve had already returned
        (RT-MESSAGING-TESTS-LEAVE-SERVE-AND-SIGNAL-THREADS-RUNNING, review w1118a.52 D13). One deadline
        covers every join: a worker caught mid-pass finishes on its daemon thread."""

        self.liveness_stop.set()
        wake = getattr(self, "settle_wake", None)
        if wake is not None:
            wake.set()
        # The re-key ticker and the schedule ticker sleep on ``liveness_stop`` itself, so they end at once; they are
        # joined like the rest (RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED, defect 3).
        threads = [getattr(self, name, None) for name in (
            "settle_pusher_thread", "delivery_drain_thread", "build_tick_thread",
            "default_model_reconcile_thread", "rekey_ticker_thread", "scheduler_thread")]
        runner = getattr(self, "queued_send_runner", None)
        if runner is not None:
            from agent_runtime.chat_turn import wake_queued_send_runner

            wake_queued_send_runner()
            threads.append(getattr(runner, "thread", None))
        deadline = time.monotonic() + timeout
        for thread in threads:
            if isinstance(thread, threading.Thread) and thread is not threading.current_thread():
                thread.join(max(0.0, deadline - time.monotonic()))

    def _another_serve_owns_this_root(self) -> bool:
        """This serve asked for the socket lane and a LIVE owner holds it.

        A serve that never asked for the lane has no owner to defer to, and neither has the embedded
        phone serve: its ``socket`` block is its call door's and never ``lock_held_by``."""

        if self.socket_block.get("outcome") == "disabled":
            return False
        from agent_runtime.serve import LOCK_OUTCOME_HELD

        return self.socket_block.get("outcome") == LOCK_OUTCOME_HELD

    def _start_default_model_reconcile(self) -> None:
        """Run the injected ``default_model_reconcile`` once, on its own daemon thread after ``ready``.

        Off the boot critical path because the recommendation it writes may read a provider catalog
        over the network. Bound to this serve's own home (``process_home_scope``), never the ambient
        one a persona prewarm can mirror. Not on a serve that found another live owner of the root:
        the owner's reconcile writes the same profile. Never raises.
        """

        reconcile = getattr(self, "default_model_reconcile", None)
        if reconcile is None or self._another_serve_owns_this_root():
            return

        def _reconcile() -> None:
            from agent_runtime.install_roots import process_home_scope

            with process_home_scope(self.serve_request_home, head_home=getattr(self, "serve_head_home", None)):
                reconcile()

        self.default_model_reconcile_thread = start_serve_thread(
            start_or_warn, args=(_reconcile, "default model reconcile did not run"), name="harness-serve-default-model")
