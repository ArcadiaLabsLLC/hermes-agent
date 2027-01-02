"""The serve's request workers: the shared lane, the read lane, the answer lane and what is only shown, all timed.

A bounded read a person waits on runs on its own lane (:meth:`RequestPool.submit_read`), so work parked on the
shared one cannot starve it; a person's Allow, Deny or Stop runs on a third (:meth:`RequestPool.submit_answer`),
which neither work nor reads take; what a page only shows on a fourth
(:meth:`RequestPool.submit_shown`), as it waits there for a message on its way.
:class:`RequestPool` keeps one ``submit`` / ``shutdown`` face; the drain joins them all.

Within a lane the next free worker takes the waiting job with the highest rank, the oldest first (:func:`rank_of`).
A rank decides who starts next and nothing else: a job that runs is never interrupted. A waiting read whose client
hung up is dropped; anything that may change something runs, as its person left believing it does.
"""

from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from typing import Any, Callable

from agent_runtime.observability import (
    A_CHATS, BEHIND, CANCELLED, FAILED, FINISHED, PERSON_WAITS, REQUEST, computed_here, work_inside, work_opened, work_passed)
from agent_runtime.serve_process.frames import _job
from agent_runtime.vocabulary import ServeScope, serve_scope_bound, start_ends_in, waits_from_now, works_for_who_waits

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: Workers of the read lane (:meth:`RequestPool.submit_read`): reads only. Eternia asks for eight lists
#: together when it opens; with fewer workers the quick ones (workspaces, realms) wait behind the slow ones.
READ_LANE_WORKERS = 8
#: Workers of the answer lane (:meth:`RequestPool.submit_answer`). Each press may wait seconds on a busy chat process,
#: and presses come one or two at a time.
ANSWER_LANE_WORKERS = 4
#: Workers of the lane for what is only shown (:meth:`RequestPool.submit_shown`). What is computed here comes one after
#: another (``rpc_methods.console_operations``); a list of models or a limit may ask its provider for long.
SHOWN_LANE_WORKERS = 4
#: A shared-lane wait or run at least this long is logged (:data:`SHARED_LANE_SLOW_RECEIPT`).
SHARED_LANE_SLOW_MS = 1000
SHARED_LANE_SLOW_RECEIPT = (
    "shared_lane_slow lane=%s label=%s queue_ms=%d run_ms=%d cpu_ms=%d write_ms=%d busy_at_submit=%d origin=%s")

#: The rollup's window: one ``lane_rollup`` line per lane per this many seconds of traffic.
LANE_ROLLUP_WINDOW_S = 60.0
#: How many methods and origins a rollup line names (the busiest; the rest are counted in the totals).
LANE_ROLLUP_TOP = 8
LANE_ROLLUP_RECEIPT = (
    "lane_rollup lane=%s window_s=%d requests=%d queue_ms=%d run_ms=%d cpu_ms=%d write_ms=%d max_queue_ms=%d "
    "methods=%s origins=%s"
)


class LaneRollup:
    """Every shared- and read-lane job, counted (RT-FU-EVERY-REQUEST-SAYS-WHO-IN-ETERNIA-ASKED-AND-HOW-LONG-IT-WAITED).

    ``shared_lane_slow`` names only the jobs that waited or ran a second; this counts all of them:
    per lane, requests by method and by origin, and the queued and run totals. A lane's window
    closes at the first job that ends :data:`LANE_ROLLUP_WINDOW_S` after the window opened, which
    logs ONE :data:`LANE_ROLLUP_RECEIPT` line for it — no timer thread, no line for an idle lane,
    no line per request. A record is two dict increments under one lock.

    ``run_ms`` is the work alone, ``write_ms`` the writing of its answer. ``cpu_ms`` is what the worker's own thread
    computed for the work; the rest of ``run_ms`` it waited, for a file, a lock or the interpreter's turn."""

    def __init__(self, window_s: float = LANE_ROLLUP_WINDOW_S) -> None:
        self.window_s = float(window_s)
        self._lock = threading.Lock()
        self._windows: dict[str, dict[str, Any]] = {}

    def record(self, lane: str, label: str, origin: str, queue_ms: float, run_ms: float, cpu_ms: float,
               write_ms: float, *, now: float) -> None:
        with self._lock:
            window = self._windows.get(lane)
            if window is None:
                window = self._windows[lane] = _open_window(now)
            window["requests"] += 1
            window["queue_ms"] += queue_ms
            window["run_ms"] += run_ms
            window["cpu_ms"] += cpu_ms
            window["write_ms"] += write_ms
            window["max_queue_ms"] = max(window["max_queue_ms"], queue_ms)
            window["methods"][label] = window["methods"].get(label, 0) + 1
            window["origins"][origin] = window["origins"].get(origin, 0) + 1
            if now - window["opened"] < self.window_s:
                return
            self._windows[lane] = _open_window(now)
        logger.info(LANE_ROLLUP_RECEIPT, lane, round(now - window["opened"]), window["requests"],
                    window["queue_ms"], window["run_ms"], window["cpu_ms"], window["write_ms"], window["max_queue_ms"],
                    _top(window["methods"]), _top(window["origins"]))


def _open_window(now: float) -> dict[str, Any]:
    return {"opened": now, "requests": 0, "queue_ms": 0.0, "run_ms": 0.0, "cpu_ms": 0.0, "write_ms": 0.0,
            "max_queue_ms": 0.0, "methods": {}, "origins": {}}


def _top(counts: dict[str, int]) -> str:
    """``name:count`` of the busiest :data:`LANE_ROLLUP_TOP`, comma-joined (``-`` when none)."""

    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:LANE_ROLLUP_TOP]
    return ",".join(f"{name}:{count}" for name, count in ranked) or "-"


def rank_of(origin: str, *, long_run: bool = False) -> int:
    """Who waits for a request: nobody for what Eternia reads ahead or asks by a clock (the ``trigger`` of its
    ``request_origin`` token), nobody by the second for work of minutes, else a person."""

    trigger = origin.rsplit("/", 1)[-1]
    if trigger == "launch_read_ahead" or trigger.startswith("timer:"):
        return BEHIND
    return A_CHATS if long_run else PERSON_WAITS


def _always() -> bool:
    return True


class _Lane(ThreadPoolExecutor):
    """Workers that take the waiting job with the highest rank first. Each job put in is one turn of a worker."""

    def __init__(self, workers: int, prefix: str) -> None:
        super().__init__(max_workers=workers, thread_name_prefix=prefix)
        self._jobs: list[tuple[int, int, Future, Callable[[], Any], Callable[[], None]]] = []
        self._numbers, self._jobs_lock = itertools.count(), threading.Lock()

    def put(self, rank: int, work: Callable[[], Any], dropped: Callable[[], None]) -> Future:
        """*work* in its turn. ``dropped`` is told instead when the future was cancelled first."""

        job = (rank, next(self._numbers), future := Future(), work, dropped)
        with self._jobs_lock:  # a refused turn leaves no job behind
            self.submit(self._take)
            heapq.heappush(self._jobs, job)
        return future

    def _take(self) -> None:
        with self._jobs_lock:
            _rank, _number, future, work, dropped = heapq.heappop(self._jobs)
        if not future.set_running_or_notify_cancel():
            dropped()
            return
        try:
            result = work()
        except BaseException as failure:
            future.set_exception(failure)
        else:
            future.set_result(result)


class RequestPool:
    """The shared request lane (``size`` workers), the read lane (:data:`READ_LANE_WORKERS`), the answer lane
    (:data:`ANSWER_LANE_WORKERS`) and the lane of what is only shown (:data:`SHOWN_LANE_WORKERS`)."""

    def __init__(self, size: int, *, scope: ServeScope | None = None) -> None:
        workers = max(1, int(size))
        #: The serve's scope every job here runs bound to (``vocabulary.serve_scope``): a pool worker
        #: starts with an empty context, so without it a request would read no serve's owners.
        self.scope = scope
        self.shared = _Lane(workers, "harness-serve")
        self.reads = _Lane(READ_LANE_WORKERS, "harness-serve-read")
        self.answers = _Lane(ANSWER_LANE_WORKERS, "harness-serve-answer")
        self.shown = _Lane(SHOWN_LANE_WORKERS, "harness-serve-shown")
        self._shared_lock = threading.Lock()
        self._running = {"shared": 0, "read": 0, "answer": 0, "shown": 0}
        #: Every job counted, one line per lane per minute (``lane_rollup``).
        self.rollup = LaneRollup()

    def submit(self, fn: Callable[..., Any], *args: Any, label: str = "-", origin: str = "-",
               long_run: bool = False) -> Future:
        """Work on the shared lane, timed: a wait or a run past :data:`SHARED_LANE_SLOW_MS` logs
        ``shared_lane_slow`` (its label, its times and the workers busy when it was
        submitted), so a deferred reply the client gave up on (``rpc_timeout``) names what held
        the lane (lane w1123k-chatissues)."""

        return self._timed_submit(self.shared, "shared", fn, args, label, origin, rank_of(origin, long_run=long_run))

    def submit_read(self, fn: Callable[..., Any], *args: Any, label: str = "-", origin: str = "-",
                    wanted: Callable[[], bool] = _always) -> Future:
        """A bounded read a person waits on (``serve_rpc.protocol.defer_read``: the chat list, a
        console inspection, history recovery) on the read lane (:data:`READ_LANE_WORKERS`), which no
        argv request ever takes, so work parked on a busy chat cannot starve it. Timed like
        :meth:`submit` (``lane=read``). Once ``wanted`` says no, a read still waiting is dropped in its turn."""

        return self._timed_submit(self.reads, "read", fn, args, label, origin, rank_of(origin), wanted)

    def submit_shown(self, fn: Callable[..., Any], *args: Any, label: str = "-", origin: str = "-",
                     wanted: Callable[[], bool] = _always) -> Future:
        """A read that is long to compute and only shown (``serve_rpc.protocol.defer_shown``). Like :meth:`submit_read`,
        but no agent stands back for it."""

        return self._timed_submit(self.shown, "shown", fn, args, label, origin, rank_of(origin), wanted)

    def submit_answer(self, fn: Callable[..., Any], *args: Any, label: str = "-", origin: str = "-") -> Future:
        """A person's answer to what an agent waits on, or their Stop (``serve_rpc.protocol.defer_answer``), on the
        answer lane. Only work that itself never waits for the shared lane may run here. Timed like :meth:`submit`
        (``lane=answer``)."""

        return self._timed_submit(self.answers, "answer", fn, args, label, origin, PERSON_WAITS)

    def _timed_submit(self, lane: _Lane, name: str, fn: Callable[..., Any], args: tuple[Any, ...], label: str,
                      origin: str, rank: int, wanted: Callable[[], bool] = _always) -> Future:
        submitted = time.monotonic()
        with self._shared_lock:
            busy = self._running[name]
        # A command line may hold a path or a name somebody chose: it is recorded as what it is, a command.
        work = work_opened("command" if label.startswith("argv:") else label, rank, REQUEST)

        # The shared lane holds work of minutes, which nobody's agents stand back for, nor for what is only shown.
        # MUTATION: leave the rank out and test_only_what_somebody_waits_for_is_waited_for counts a read ahead.
        waited = name in ("read", "answer") and rank == PERSON_WAITS

        def _dropped() -> None:
            if work is not None:
                work.ended(CANCELLED)

        def _timed() -> Any:
            if not wanted():
                return _dropped()
            _job.made, refused = None, True
            if work is not None:
                work.began(here=True)
            started, computed = time.monotonic(), computed_here()
            with self._shared_lock:
                self._running[name] += 1
            try:
                with serve_scope_bound(self.scope), work_inside(work), works_for_who_waits() if waited else nullcontext():
                    answer = fn(*args)
                refused = False
                return answer
            finally:
                ended = time.monotonic()
                made, cpu, refused = _job.made or (ended, computed_here(), refused)
                with self._shared_lock:
                    self._running[name] -= 1
                queue_ms, run_ms, write_ms = (started - submitted) * 1e3, (made - started) * 1e3, (ended - made) * 1e3
                cpu_ms = (cpu - computed) / 1e6
                if work is not None:
                    work.ended(FAILED if refused else FINISHED, cpu_ns=cpu - computed, ran_ms=run_ms)
                    with work_inside(work):
                        work_passed("answer.write", write_ms)
                if max(queue_ms, run_ms + write_ms) >= SHARED_LANE_SLOW_MS:
                    logger.info(SHARED_LANE_SLOW_RECEIPT, name, label, queue_ms, run_ms, cpu_ms, write_ms, busy, origin)
                self.rollup.record(name, label, origin, queue_ms, run_ms, cpu_ms, write_ms, now=ended)

        if not waited:
            return lane.put(rank, _timed, _dropped)
        answered = waits_from_now()
        try:
            future = lane.put(rank, _timed, _dropped)
        except BaseException:
            answered()
            raise
        future.add_done_callback(lambda _done: answered())
        return future

    def shutdown(self, wait: bool = True) -> None:
        """Stop every lane taking work, then (``wait``) join them all."""

        # MUTATION: leave it out and test_a_stop_waits_for_no_start does.
        start_ends_in(-1)
        lanes = (self.shared, self.reads, self.answers, self.shown)
        for lane in lanes:
            lane.shutdown(wait=False)
        if wait:
            for lane in lanes:
                lane.shutdown(wait=True)
