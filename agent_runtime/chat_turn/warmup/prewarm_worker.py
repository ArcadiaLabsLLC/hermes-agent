"""One background worker for prewarm work: a keyed, priority-ordered queue drained by ONE daemon thread.

Both prewarms (``persona_prewarm``'s memo warm and ``persona_chat_actor_prewarm``'s
resident-actor construction) are a queue in front of one unit of work, drained by
a single thread so two warms never race for the same caches or the same workdir
lock. Each module keeps its OWN :class:`PrewarmWorker` (two kinds of work, two
threads, each with its own timing); this class is the queue and the thread.

What a worker guarantees:

* **One thread that never dies.** Every raise from the work callback is contained
  and logged; a raise that escaped would silently turn every later request into a
  no-op, whose only symptom is the slow first turn the prewarm exists to prevent.
  The thread is a daemon: a process shutting down does not wait on a warm.
* **Keyed.** A key is queued at most once. A request for a key already queued at
  the same or a higher priority, parked, or running answers ``already_running``;
  a request at a higher priority for a key still queued answers ``promoted`` and
  the earlier entry is skipped as superseded when it comes up.
* **Ordered.** Lower priority numbers run first; FIFO within a priority.
* **Dispositions.** The callback answers what happens to its item: :data:`DONE`
  (dropped), :data:`DEFER` (parked until :meth:`PrewarmWorker.resume_idle`, which
  requeues every parked item still pending at its priority) or :data:`REQUEUE`
  (queued again now, behind what is queued).
* **A payload per key.** A request may carry one (the chat actor's opening
  connection): a newer request's payload replaces it, a deferred or requeued item
  keeps its own unless a newer one arrived while it ran, a finished item drops it.

``models`` layer, standard library only.
"""

from __future__ import annotations

import heapq
import itertools
import logging
import threading
from typing import Any, Callable, Hashable

__layer__ = "models"

logger = logging.getLogger(__name__)

#: The item is finished: drop it and its payload.
DONE = "done"
#: Park the item until the next idle signal (:meth:`PrewarmWorker.resume_idle`).
DEFER = "defer"
#: Queue the item again now, behind everything already queued at its priority.
REQUEUE = "requeue"

STARTED = "started"
PROMOTED = "promoted"
ALREADY_RUNNING = "already_running"

#: ``work(key, payload, priority) -> DONE | DEFER | REQUEUE``.
Work = Callable[[Any, Any, int], str]


class PrewarmWorker:
    """A keyed priority queue and the one daemon thread that drains it (see the module docstring)."""

    def __init__(
        self,
        work: Work,
        *,
        name: str,
        autostart: bool = False,
        after_item: Callable[[], None] | None = None,
    ) -> None:
        """``autostart``: the first :meth:`request` starts the thread; otherwise :meth:`start` does.
        ``after_item``: called on the worker thread after each item's disposition is applied
        (contained like the work itself)."""

        self._work = work
        self._name = name
        self._autostart = autostart
        self._after_item = after_item
        self._cond = threading.Condition()
        self._heap: list[tuple[int, int, Hashable]] = []
        self._sequence = itertools.count()
        #: key -> (priority, sequence of its live heap entry); parked and running keys too.
        self._pending: dict[Hashable, tuple[int, int]] = {}
        self._parked: set[Hashable] = set()
        self._payloads: dict[Hashable, Any] = {}
        self._running: tuple[Hashable, int] | None = None
        self._busy = False
        self._thread: threading.Thread | None = None
        self._stopped = False

    # ── the queue ─────────────────────────────────────────────────────────────

    def request(self, key: Hashable, *, priority: int = 0, payload: Any = None) -> str:
        """Queue ``key`` at ``priority``; ``STARTED``, ``PROMOTED`` or ``ALREADY_RUNNING``.

        A non-None ``payload`` replaces the key's payload whatever the answer."""

        with self._cond:
            if payload is not None:
                self._payloads[key] = payload
            held = self._pending.get(key)
            running = self._running is not None and self._running[0] == key
            if held is not None and (priority >= held[0] or running):
                return ALREADY_RUNNING
            self._parked.discard(key)
            self._push_locked(key, priority)
        if self._autostart:
            self.start()
        return STARTED if held is None else PROMOTED

    def resume_idle(self) -> None:
        """Requeue every parked item still pending, at its own priority."""

        with self._cond:
            for key in tuple(self._parked):
                self._push_locked(key, self._pending[key][0])
            self._parked.clear()

    def running(self) -> tuple[Hashable, int] | None:
        """The ``(key, priority)`` the worker is running, or None while it waits."""

        with self._cond:
            return self._running

    def pending(self) -> dict[Hashable, int]:
        """Every key queued, parked or running, with its priority."""

        with self._cond:
            return {key: held[0] for key, held in self._pending.items()}

    def payload(self, key: Hashable) -> Any:
        """The payload waiting for ``key``'s next run, or None."""

        with self._cond:
            return self._payloads.get(key)

    def payloads(self) -> dict[Hashable, Any]:
        with self._cond:
            return dict(self._payloads)

    def join(self, timeout: float | None = None) -> bool:
        """Wait until nothing is queued and no item is in flight (parked items do not count)."""

        with self._cond:
            return self._cond.wait_for(lambda: not self._heap and not self._busy, timeout)

    # ── the thread ────────────────────────────────────────────────────────────

    def start(self) -> bool:
        """Start the thread if it is not running. Idempotent; False once stopped."""

        with self._cond:
            return self._start_locked()

    def is_alive(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def stop(self, timeout: float | None = None) -> bool:
        """Let the thread end once its current item is done; True if it has ended.

        Waits only when ``timeout`` is given (a process-state reset forgets the thread)."""

        with self._cond:
            self._stopped = True
            self._cond.notify_all()
            thread = self._thread
        if thread is None:
            return True
        if timeout is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return not thread.is_alive()

    def _start_locked(self) -> bool:
        if self._stopped:
            return False
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._drain, name=self._name, daemon=True)
            self._thread.start()
        return True

    def _push_locked(self, key: Hashable, priority: int) -> None:
        sequence = next(self._sequence)
        self._pending[key] = (priority, sequence)
        heapq.heappush(self._heap, (priority, sequence, key))
        self._cond.notify_all()

    def _next_locked(self) -> tuple[Hashable, int, Any] | None:
        """The next live item, now running; None once stopped."""

        while True:
            self._cond.wait_for(lambda: self._heap or self._stopped)
            if self._stopped:
                return None
            priority, sequence, key = heapq.heappop(self._heap)
            if self._pending.get(key) != (priority, sequence):
                self._cond.notify_all()  # a superseded entry: a joiner may be waiting on the heap
                continue
            self._running = (key, priority)
            self._busy = True
            return key, priority, self._payloads.pop(key, None)

    def _drain(self) -> None:
        while True:
            with self._cond:
                item = self._next_locked()
            if item is None:
                return
            key, priority, payload = item
            try:
                disposition = self._work(key, payload, priority)
            except Exception:
                disposition = DONE
                logger.warning("%s: work for %s raised; the item is dropped", self._name, key, exc_info=True)
            with self._cond:
                self._running = None
                if disposition == DEFER:
                    self._parked.add(key)
                    self._keep_payload_locked(key, payload)
                elif disposition == REQUEUE:
                    self._push_locked(key, priority)
                    self._keep_payload_locked(key, payload)
                else:
                    self._pending.pop(key, None)
                    # A payload that arrived while it ran belonged to this run, never a later one.
                    self._payloads.pop(key, None)
            if self._after_item is not None:
                try:
                    self._after_item()
                except Exception:
                    logger.warning("%s: after-item hook raised", self._name, exc_info=True)
            with self._cond:
                self._busy = False
                self._cond.notify_all()

    def _keep_payload_locked(self, key: Hashable, payload: Any) -> None:
        if payload is not None:
            self._payloads.setdefault(key, payload)


__all__ = ["ALREADY_RUNNING", "DEFER", "DONE", "PROMOTED", "PrewarmWorker", "REQUEUE", "STARTED"]
