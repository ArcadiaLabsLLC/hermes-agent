"""How a serve ends: the stdio reader's loop, the drain's terminal, the plain shutdown, the stdio owner.

A stdio ``shutdown`` is an ORDER and EOF is an OBSERVATION; they part in ``_serve_until_eof``. An
order ends the runtime; EOF on a ``--service`` means the starter detached, so the runtime says so
once, stops writing to the pipe and parks until something asks it to stop. Every ending closes the
socket lane, drops the registry row and writes the end reason (RL-16), in that order.
"""

from __future__ import annotations

import os
from typing import Any

from hermes_cli.harness_parts.serve.boot_records import unregister_row
from hermes_cli.harness_parts.serve.constants import (
    _DRAIN_ABANDON_GRACE_SECONDS,
    _SERVICE_PARK_POLL_SECONDS,
    DRAIN_TIMEOUT_EXIT_CODE,
    READER_STOP,
)
from hermes_cli.harness_parts.serve.end_reason import (
    EndReason,
    _install_service_stop_signal,
    _restore_service_stop_signal,
)

__layer__ = "lanes"

__all__ = ["ServeEnding"]


class ServeEnding:
    """The ending half of :class:`~hermes_cli.harness_parts.serve.session.ServeSession`."""

    def _serve_until_eof(self) -> int:

        stdio_shutdown = False
        try:
            for raw in self.reader:
                line = raw.strip()
                if not line:
                    continue
                if self._handle_line(line, self.frames) == READER_STOP:
                    stdio_shutdown = True
                    break
            # A stdio ``shutdown`` is an ORDER and EOF is an OBSERVATION, and
            # until service mode existed the loop could not tell them apart —
            # both simply ended the reader. They part here, and only here: an
            # order still ends the runtime exactly as it always has (which is
            # what makes ``--service`` safe for Update/Repair to keep using),
            # while EOF on a service means the starter closed its end and
            # walked away.
            if self.service and not stdio_shutdown:
                self._detach_stdio_owner()
                self._park_until_service_stop()
        except BaseException:
            # The reader itself failed: unwind as before — the pool is joined on
            # the way out, and the exception is the run's to record.
            self.reader_unwound.set()
            self.pool.shutdown(wait=self.pool_shutdown_wait)
            raise
        # The reader is done; from here the process is unwinding normally,
        # which is what the drain monitor's grace window is waiting to see.
        self.reader_unwound.set()
        if self.drain_state is None:
            return self._end_without_drain(stdio_shutdown)
        # ``wait`` is True everywhere except after a drain TIMEOUT, where the
        # whole point is that the remaining work has already outlived its
        # deadline and joining it would restore the hang. The drain's own exit
        # watchdog bounds this join; the drain owns the lane and the lock.
        self.pool.shutdown(wait=self.pool_shutdown_wait)
        self._stop_background_workers()
        return self._await_drain_terminal()

    def _await_drain_terminal(self) -> int:
        """The reader ended while a drain was in progress: its verdict, or ``drain_abandoned``.

        The drain owns the terminal frame (``drain_complete`` / ``drain_timeout``);
        emitting ``shutdown`` as well would tell a consumer that a TIMED-OUT drain
        ended cleanly — the one thing it must not conclude. But the reader can get
        here BEFORE the monitor has published anything: a `shutdown` op, or the
        pipe reaching EOF, while a drain is still in progress. A drain that exits
        silently is exactly the crash it exists to replace, so wait a bounded moment
        for the monitor (the pool is already joined, so it is normally one poll
        away) and, if it never publishes, say so in a typed frame of its own.
        """

        if self.drain_finished.wait(_DRAIN_ABANDON_GRACE_SECONDS):
            # ``_finish_drain`` published the frame, closed the socket lane, and
            # unregistered; ``drain_exit_code`` is its verdict, not this path's.
            return self.drain_exit_code
        if self.drain_terminal_published.is_set():
            # A drain that already DECIDED how it ended owns the terminal frame;
            # publishing ``drain_abandoned`` on top of a completed drain told a
            # supervisor that a successful restart gave up, and exited 3 on it.
            # The exit watchdog covers the case where the publisher is the thing
            # that hung.
            return self.drain_exit_code
        abandoned = {
            "event": "drain_abandoned",
            "pid": os.getpid(),
            "boot_id": self.boot_id,
            **self.drain_state.counters(),
            "drain_ms": self.drain_state.elapsed_ms(),
            "detail": (
                "the transport closed while a drain was still in "
                "progress; the drain published no terminal frame"
            ),
        }
        self._emit_stdio(abandoned)
        self._broadcast_lanes(abandoned)
        self._close_socket_lane(reason="drain_abandoned")
        self._unregister_instance(reason="drain_abandoned")
        self._note_end(EndReason.DRAINED)
        self._write_end()
        # Nonzero on purpose, and the SAME code a timeout uses: a supervisor
        # must be able to tell "drained" from "gave up".
        return DRAIN_TIMEOUT_EXIT_CODE

    def _end_without_drain(self, stdio_shutdown: bool) -> int:
        """A stdio ``shutdown`` or EOF with no drain: a bounded join, and on EOF the lane goes FIRST.

        The fix for the 2026-09-26 wedge (``X:/wt/_holds/serve-wedge-0926``): this
        tail joined the pool (``shutdown(wait=True)``, unbounded) BEFORE closing the
        socket lane, releasing the owner lock, unregistering and writing the end
        note, so ONE worker that never returned — the stdio consumer's own standing
        ``harness stream`` — kept a dead runtime registered as the live socket owner,
        listener open, for two hours while every launcher attached to it.

        Now the join is bounded by the drain's exit deadline — held only by a chat turn
        or a long run, the holds a drain honours — after which the process is taken
        down. On EOF (the parent is gone) the runtime stops being the owner before it
        waits for anything. A ``shutdown`` ORDER keeps the old order: its sender is
        alive and reading, and work it queued in front of the order still runs as
        the registered runtime (``test_serve_service_foundations``).
        """

        # RL-16. The two events that reach this line are the two service mode
        # taught the loop to tell apart, and the sidecar keeps them apart too: a
        # stdio ``{"op":"shutdown"}`` is an ORDER somebody gave, while EOF is an
        # OBSERVATION that the pipe closed. ``stdin_eof`` is unreachable under
        # ``--service`` by construction — there EOF parks instead of exiting —
        # so it is a word only a launcher's stdio child can ever write.
        self.liveness_stop.set()
        self._note_end(EndReason.SHUTDOWN_OP if stdio_shutdown else EndReason.STDIN_EOF)
        shutdown_frame: dict[str, Any] = {"event": "shutdown", "pid": os.getpid()}
        if stdio_shutdown:
            stuck = self._join_pool_within_exit_deadline()
            self._give_up_the_lane(shutdown_frame)
        else:
            self._give_up_the_lane(shutdown_frame)
            stuck = self._join_pool_within_exit_deadline()
        if stuck is None:
            self._emit_stdio(shutdown_frame)
            return 0
        self._emit_stdio({**shutdown_frame, "stuck_request_ids": stuck})
        if self.hard_exit is not None:
            self.hard_exit(DRAIN_TIMEOUT_EXIT_CODE)
        return DRAIN_TIMEOUT_EXIT_CODE

    def _give_up_the_lane(self, shutdown_frame: dict[str, Any]) -> None:
        if self._suggestions is not None:
            self._suggestions.close()
        # Socket clients hear it BEFORE the transport closes under them: an
        # attached client whose socket simply died could not tell a clean
        # service shutdown from a crash.
        self._broadcast_lanes(shutdown_frame)
        self._close_socket_lane(reason="shutdown")
        self._unregister_instance(reason="shutdown")
        self._write_end()

    def _note_end(self, reason: str) -> None:
        """Latch WHY this runtime is ending. Inert when unarmed; never raises."""

        if self.end_reason is not None:
            self.end_reason.note(reason)

    def _write_end(self, reason: str | None = None) -> None:
        """Put the record on disk NOW, for a path that will not reach ``atexit``.

        The drain's exit is ``os._exit``; a signal handler's is the OS. Both run
        no interpreter shutdown at all, so the fallback hook is not a fallback
        for them.
        """

        if self.end_reason is not None:
            self.end_reason.write(reason)

    def _unregister_instance(self, reason: str = "shutdown") -> None:
        """Drop this serve's registry row (``boot_records.unregister_row``). Idempotent, never raises."""

        unregister_row(self.shell, self.store_root_path, log=self._service_log, boot_id=self.boot_id, reason=reason)

    def _detach_stdio_owner(self) -> None:
        """The starter has gone; stop writing to its pipe and say so once.

        Order matters and is the whole function: the receipt is published
        BEFORE the sink is swapped, so a starter that is merely slow to
        close (or a socket client attached right now) actually sees it, and
        a starter that has already gone costs one swallowed
        ``BrokenPipeError`` instead of taking the runtime down with it.
        """

        detached = {
            "event": "stdio_owner_detached",
            "pid": os.getpid(),
            "boot_id": self.boot_id,
            "starter_pid": self.starter_pid,
        }
        self._service_log(detached)
        # Attached socket clients are owed this too: from here the runtime
        # answers only them, and "the launcher that started this closed" is
        # a fact a client showing a runtime sheet wants without asking.
        self._broadcast_lanes(detached)
        self.frames.detach()

    def _park_until_service_stop(self) -> None:
        """Hold the main thread open until something asks the service to stop.

        This is the ENTIRE lifetime change. The reader is gone, the pool and
        both socket lanes are untouched and still serving, and the thread
        that used to be blocked on ``os.read`` is blocked here instead —
        so when it is released, the finalization below it runs exactly as
        it does for a stdio EOF. Nothing is skipped, nothing is duplicated.

        The event is the mechanism; the poll is a bound. See
        ``_SERVICE_PARK_POLL_SECONDS``.
        """

        saved = _install_service_stop_signal(self.service_stop, note=self._note_end)
        try:
            while not self.service_stop.wait(_SERVICE_PARK_POLL_SECONDS):
                if self.drain_terminal_published.is_set():
                    break
        finally:
            _restore_service_stop_signal(saved)
