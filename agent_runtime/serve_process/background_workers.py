"""The workers a serve runs beside its request lanes, started after ``ready`` and joined at its end.

The liveness pump runs on every serve. The owner workers (the Work engine, the owed pass, the Lens poller, forge and ingress) run only on the serve that
owns its store root: a second runner over one store is two processes starting turns into one thread
(2026-09-26: pid 22388, a non-owner stdio child, ran 5,401 passes beside the owner's delivery drain).
Every worker stops on ``liveness_stop``, before ``shutdown``, so none can
forge a turn into a process on its way down. A worker that cannot start leaves its lane waiting for
the next serve and the serve runs on (:func:`~agent_runtime.serve_process.boot_steps.start_or_warn`).
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from agent_runtime.serve_process.boot_steps import start_or_warn
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["BackgroundWorkers"]

#: How long a serve's end waits, in all, for its background workers to finish (``_stop_background_workers``).
_WORKER_JOIN_SECONDS = 3.0
#: How long it waits for its chats to end: upstream's own stop writes what a reply has so far.
_CHATS_END_WITHIN_SECONDS = 20.0


def _start_lens_workers(stop: threading.Event) -> None:
    """One watcher writes the home's Lens store (L1), the forge gives owed Episodes their turn (L2),
    and the ingress listener is armed, bound only while a route exists (L3)."""

    def _poller() -> None:
        from agent_runtime.lens import listener_bound_since, start_lens_poller

        start_lens_poller(stop_event=stop, push_bound_since=listener_bound_since)

    def _forge() -> None:
        from agent_runtime.turn_requests import AuthorityClient
        from agent_runtime.lens import start_lens_forge
        from agent_runtime.serve_process.lens_session_turn import left_episode_turn, session_episode_forge

        client = AuthorityClient()
        start_lens_forge(stop_event=stop, forge=session_episode_forge(client), left=left_episode_turn(client))

    def _ingress() -> None:
        from agent_runtime.lens import start_lens_ingress

        start_lens_ingress(stop_event=stop)

    start_or_warn(_poller, "lens poller did not start")
    start_or_warn(_forge, "lens forge did not start")
    start_or_warn(_ingress, "lens ingress did not start")


class BackgroundWorkers:
    """The worker half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

    def _start_background_workers(self) -> None:
        self.liveness_stop = threading.Event()
        start_serve_thread(self._liveness_pump, name="harness-serve-liveness")
        if self._another_serve_owns_this_root():
            # What is owed is durable and the owner's pass settles it. A lock that could not be TAKEN for
            # another reason (``error:*``) proves no owner exists, so that serve settles it.
            self._service_log({
                "event": "owner_workers_skipped",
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

    def _start_session_owner(self) -> None:
        """This program runs its root's chats, if it holds the root's socket lock: the loser's Eternia talks to the
        winner, and the namespace verbs hold that lock. An Eternia asks for them as soon as the serve answers, so they start
        beside the rest of this boot, after the sweeps they must not see half done; otherwise the first who asks does."""

        # A loser keeps a lock it does not hold, and the engine inside the phone's app has a socket and no lock.
        # MUTATION: drop any one and test_only_the_serve_eternia_chats_through_starts_the_owner reddens.
        if None in (self.socket_lock, self.socket_server) or self.shell.kind == "embedded":
            return
        from agent_runtime.serve_process.embedded_authority import desktop_authority
        from agent_runtime.store import owner_runs_here

        self.authority = desktop_authority()
        owner_runs_here(self.authority)
        if os.environ.get("HERMES_SESSION_OWNER_CHATS") == "1":
            self.authority.begin()

    def _stop_session_owner(self) -> None:
        """Before the root's socket lock goes: the next serve's chats start at once."""
        authority, self.authority = getattr(self, "authority", None), None
        if authority is None:
            return
        from agent_runtime.store import owner_runs_here

        # MUTATION: forget it first and test_an_answer_ends_before_a_stop reads the original's words about its gateway.
        authority.close(within=_CHATS_END_WITHIN_SECONDS)
        owner_runs_here(None)

    def _start_owner_workers(self) -> None:
        """The workers only the store's owner runs, in order (the Work executor before the owed pass, whose
        settles it hears)."""

        stop, home = self.liveness_stop, self.serve_request_home

        def _work_engine() -> None:
            from agent_runtime.serve_process.work_engine import start_serve_work_engine

            start_serve_work_engine(self)

        def _owed_pass() -> Any:
            from agent_runtime.serve_process.owed_pass import start_owed_pass

            return start_owed_pass(stop_event=stop, home=home, head_home=self.serve_head_home)

        start_or_warn(_work_engine, "work engine did not start; a claim is refused door_unbound until the next serve")
        self.owed_pass_thread = start_or_warn(
            _owed_pass, "owed pass did not start; a finished request's answer waits for the next serve")
        _start_lens_workers(stop)

    def _stop_background_workers(self, timeout: float = _WORKER_JOIN_SECONDS) -> None:
        """Set ``liveness_stop``, which the workers sleep on, and join them, bounded (RT-MESSAGING-TESTS-LEAVE-SERVE-AND-SIGNAL-THREADS-RUNNING). One deadline
        covers every join: a worker caught mid-pass finishes on its daemon thread."""

        self._stop_the_clocks()
        if getattr(self, "scheduler_thread", None) is not None:
            from agent_runtime.work_schedules import wake_schedule_ticker

            wake_schedule_ticker()
        threads = [getattr(self, "scheduler_thread", None), getattr(self, "owed_pass_thread", None)]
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
