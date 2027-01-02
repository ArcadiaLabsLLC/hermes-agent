"""The serve's lifecycle ops: the asks that end this process.

``drain``, ``drain_if_idle``, ``drain_for_restart`` and ``shutdown`` — who may
ask, the deadline granted, admission closed and the doors shut — and
``stop_session_owner``, asked before a drain that replaces this install's files. The drain
itself once begun (its monitor, terminal frame and watchdog) is
:mod:`~agent_runtime.serve_process.drain`'s. Composed into
:class:`~agent_runtime.serve_process.handle_message.MessageHandling`.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from agent_runtime.serve import chats_hold, claim_idle_drain, claim_restart_drain, end_the_last_answers, no_new_owner, stop_session_owner
from agent_runtime.serve_process.constants import _DRAIN_DEADLINE_FLOOR_SECONDS, READER_STOP
from agent_runtime.serve_process.drain import _drain_deadline_seconds, _DrainState
from agent_runtime.serve_process.lanes import _LongReply
from agent_runtime.store import owner_work
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = [
    "DrainOps",
]

#: How long no new session owner may start after ``stop_session_owner`` ended one and no drain followed.
_NO_NEW_OWNER_SECONDS = 300.0


def _owner_root() -> Path:
    from hermes_constants import get_default_hermes_root, get_hermes_home

    return get_default_hermes_root(home=get_hermes_home())


class DrainOps:
    """The lifecycle half of the dispatcher: the drain asks and ``shutdown``."""

    def _op_drain(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        # Eternia asks for this as it closes. MUTATION: drain at once and test_eternia_closes_while_agents_answer is cut off.
        if (connection is None or message.get("force") is True) and self._answers_end_first():
            sink.emit({"event": "drain_deferred", "id": message.get("id"), "reason": "answers_end_first"})
            return None
        return self._request_drain(message, sink, connection, only_if_idle=False)

    def _op_drain_if_idle(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        # A boot-pinned ask (``harness serve recover --if-idle``) drains only the boot it verified.
        if "boot_id" in message and message.get("boot_id") != self.boot_id:
            sink.emit({"event": "drain_deferred", "id": message.get("id"), "reason": "boot_changed"})
            return None
        return self._request_drain(message, sink, connection, only_if_idle=True)

    def _op_drain_for_restart(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        if message.get("boot_id") != self.boot_id:
            sink.emit({"event": "drain_deferred", "reason": "boot_changed"})
            return None
        return self._request_drain(message, sink, connection, only_if_idle=False, for_restart=True)

    def _request_drain(
        self, message: dict[str, Any], sink: Any, connection: Any, *, only_if_idle: bool,
        for_restart: bool = False,
    ) -> str | None:
        if connection is not None and message.get("force") is not True:
            # The socket lane's second key. `shutdown` is refused there
            # outright because a client does not get to kill a service
            # other clients are using; `drain` is the safe replacement
            # verb, but it still ENDS this process, and any local
            # process holding the root's secret can ask. One explicit
            # field is a trivial cost for an operator and a real
            # barrier against an automated or accidental restart.
            sink.emit(
                {
                    "event": "error",
                    "error": "drain_requires_force",
                    "transport": "socket",
                    "detail": (
                        "drain over the socket ends the service for every "
                        'attached client; resend as {"op":"drain","force":true}'
                    ),
                }
            )
            return None
        # Socket clients cannot shorten the service's promised grace period.
        effective_minimum = (
            self.drain_socket_minimum_deadline_seconds
            if connection is not None
            else _DRAIN_DEADLINE_FLOOR_SECONDS
        )
        effective_deadline = _drain_deadline_seconds(
            message.get("deadline_seconds"),
            self.drain_deadline_seconds,
            minimum=effective_minimum,
        )
        chats = self.chats_hold = chats_hold()
        # Claim admission and drain together; concurrent clients share one monitor.
        with self.inflight_lock:
            existing = self.drain_state
            restart_hold = claim_restart_drain(self, chats) if for_restart else None
            if restart_hold is not None:
                return self._defer(sink, message, restart_hold)
            if existing is None and only_if_idle:
                hold = claim_idle_drain(self, chats)
                if hold is not None:
                    return self._defer(sink, message, hold)
            if existing is None:
                if not only_if_idle:
                    if self.discussion_owner is not None:
                        self.discussion_owner.begin_drain()
                listener = getattr(self, "gateway_listener", None)
                if listener:
                    listener.begin_drain()
                self.drain_state = _DrainState(effective_deadline)
                started = self.drain_state
                pending_at_start = sorted(self.inflight)
        if existing is not None:
            sink.emit(
                {
                    "event": "drain_in_progress",
                    "id": message.get("id"),
                    "drain_ms": existing.elapsed_ms(),
                    **existing.counters(),
                }
            )
            return None
        self._let_the_answers_end()
        # Stop the delivery drain (and with it the busy pump) the
        # moment we stop accepting work: it forges completed
        # dispatches back into a sender's thread, and doing that to
        # a process on its way down is exactly what the shutdown
        # path already refuses to allow. `drain_progress` frames
        # take over the liveness duty for the rest of the wait.
        self._stop_the_clocks()
        draining_frame = {
            "event": "draining",
            "id": message.get("id") if only_if_idle else None,
            "pid": os.getpid(),
            "boot_id": self.boot_id,
            "pending": len(pending_at_start),
            "request_ids": pending_at_start,
            # ``chat_turn``: agents still answer, and this takes as long as they do.
            "held_by": chats.value if chats is not None else None,
            "deadline_seconds": started.deadline_seconds,
            # What was ASKED for, beside what was granted: a client
            # that requested 0.05s and got 30 must be able to see that
            # its ask was floored rather than honoured.
            "requested_deadline_seconds": message.get("deadline_seconds"),
            "minimum_deadline_seconds": effective_minimum,
        }
        # RS-3, and it has to be BEFORE the listeners close: from the
        # next line on this lane refuses new connections, and a
        # contender that read the sidecar in that window used to see a
        # live pid and a port and conclude "serving". The stamp is what
        # lets it conclude "leaving" instead and wait the drain out
        # (``SocketOwnerLock.acquire``) rather than degrade to stdio for
        # the rest of the session — the operator's 2026-09-07 restart.
        # And BEFORE the stdio frame: a write to a dead stdio owner is the
        # one step here that can raise or block (2026-09-26), and the
        # stamp and the deadline watchdog must not sit behind it.
        if self.socket_lock is not None:
            try:
                self.socket_lock.mark_draining()
            except Exception:
                pass
        start_serve_thread(self._drain_deadline_watchdog, args=(started,), name="harness-serve-drain-deadline")
        self._emit_stdio(draining_frame)
        self._close_doors_for_drain(draining_frame, connection)
        start_serve_thread(self._drain_monitor, args=(started,), name="harness-serve-drain")
        return None

    def _let_the_answers_end(self) -> None:
        """The answers that run in this program end first, and none begins: one way for a person's Stop and for a closed
        Eternia (``serve.lifecycle.last_answers``). Until then they stand in the in-flight table as a long run does, so
        the drain waits for them past its deadline and says so."""

        # MUTATION: leave it out and test_an_answer_ends_before_a_stop's answer is cut off.
        authority = getattr(self, "authority", None)
        if authority is None or (here := authority.running()) is None:
            return
        runner, loop = here
        answers = _LongReply("answers")

        def over(_ended: Any) -> None:
            with self.inflight_lock:
                self.inflight.pop(answers.key, None)

        with self.inflight_lock:
            self.inflight[answers.key] = answers
        waits = end_the_last_answers(runner, lambda: True)
        try:
            asyncio.run_coroutine_threadsafe(waits, loop).add_done_callback(over)
        except RuntimeError:  # the chats ended this very moment
            waits.close()
            over(None)

    def _defer(self, sink: Any, message: dict[str, Any], hold: Any) -> None:
        """Say what holds this serve."""

        sink.emit({"event": "drain_deferred", "id": message.get("id"), "reason": hold.reason, "held_by": hold.value})

    def _op_stop_session_owner(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        """End this install's session owners, off the reader: it may take about a minute. ``force`` ends a running
        reply; without it a working owner is left alone and counted. Once they are gone no client on this computer
        may start one until this serve ends (its drain, or its exit), or five minutes pass without either."""

        def stop() -> None:
            # MUTATION: let go of it once answered and test_no_owner_starts_between_the_stop_and_the_drain reddens.
            root, every_account = _owner_root(), message.get("every_account") is True
            with no_new_owner(root, every_account=every_account):
                mine = owner_work()
                if mine.busy and message.get("force") is not True:
                    sink.emit({"event": "session_owner_stop", "id": message.get("id"), "state": "replying",
                               "chats": len(mine.chats), "other_accounts_chats": 0, "reason": None})
                    return
                self._stop_session_owner()
                ended = stop_session_owner(root, force=message.get("force") is True, every_account=every_account)
                sink.emit({"event": "session_owner_stop", "id": message.get("id"), "state": ended.state,
                           "chats": ended.chats, "other_accounts_chats": ended.other_accounts, "reason": ended.reason})
                if ended.state == "gone":
                    self.drain_finished.wait(_NO_NEW_OWNER_SECONDS)
            if not self.drain_finished.is_set():  # nothing was replaced after all: this serve goes on, and so do its chats
                self._start_session_owner()

        start_serve_thread(stop, name="harness-serve-owner-stop")
        return None

    def _close_doors_for_drain(self, draining_frame: dict[str, Any], connection: Any) -> None:
        """Refuse new connections and tell every client.

        New connections are refused from here on BOTH doors (existing ones stay
        up to be told how it ends), and every attached client hears it at the
        same moment the stdio supervisor does."""

        for _lane in (self.socket_server, self.gateway_server, getattr(getattr(self, "reverse_lanes", None), "calls", None)):
            if _lane is None:
                continue
            try:
                _lane.begin_drain()
            except Exception:
                pass
        self._broadcast_lanes(draining_frame)

    def _op_shutdown(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        if connection is not None:
            # A socket client does NOT get to kill a service other
            # clients are using. `drain` is the multi-client lifecycle
            # verb — it refuses new work, lets in-flight work land, and
            # accounts for both — and `shutdown` stays what it has
            # always been: the verb of the process that owns the pipe.
            sink.emit(
                {
                    "event": "error",
                    "error": "op_not_available_on_socket",
                    "detail": (
                        "shutdown is the stdio owner's verb; use "
                        '{"op":"drain"} to replace the service safely'
                    ),
                }
            )
            return None
        return READER_STOP
