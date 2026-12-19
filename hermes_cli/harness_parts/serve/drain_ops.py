"""The serve's lifecycle ops: the asks that end this process.

``drain``, ``drain_if_idle``, ``drain_for_restart`` and ``shutdown`` — who may
ask, the deadline granted, admission closed and the doors shut. The drain
itself once begun (its monitor, terminal frame and watchdog) is
:mod:`~hermes_cli.harness_parts.serve.drain`'s. Composed into
:class:`~hermes_cli.harness_parts.serve.handle_message.MessageHandling`.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from agent_runtime.serve import claim_idle_drain, claim_restart_drain
from hermes_cli.harness_parts.serve.constants import _DRAIN_DEADLINE_FLOOR_SECONDS, READER_STOP
from hermes_cli.harness_parts.serve.drain import _drain_deadline_seconds, _DrainState
from hermes_cli.harness_parts.serve.manifest import _is_gateway

__layer__ = "lanes"

__all__ = [
    "DrainOps",
]


class DrainOps:
    """The lifecycle half of the dispatcher: the drain asks and ``shutdown``."""

    def _op_drain(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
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
        if _is_gateway(connection):
            # A paired device does not get to end a runtime other
            # clients are using — not even at `console` tier, because
            # `drain` is not a level mutation the tier speaks about: it
            # is the lifecycle verb, and its effect is that this process
            # stops and every other attached client is disconnected. A
            # phone deciding that for the desktop it is a guest on is
            # the wrong default, and "restart the runtime from my phone"
            # is a verb somebody can add on purpose later. The refusal
            # mirrors `shutdown`'s rather than inventing a shape, and
            # `ops_manifest(transport="gateway")` already said so, so a
            # well-behaved client never reaches this line.
            sink.emit(
                {
                    "event": "error",
                    "error": "op_not_available_on_gateway",
                    "detail": (
                        "drain ends this runtime for every attached "
                        "client; it is the local console's verb"
                    ),
                }
            )
            return None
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
        # Claim admission and drain together; concurrent clients share one monitor.
        with self.inflight_lock:
            existing = self.drain_state
            restart_hold = claim_restart_drain(self.inflight.values()) if for_restart else None
            if restart_hold is not None:
                sink.emit({"event": "drain_deferred", "id": message.get("id"),
                           "reason": restart_hold.reason, "held_by": restart_hold.value})
                return None
            if existing is None and only_if_idle:
                hold = claim_idle_drain(self)
                if hold is not None:
                    sink.emit({"event": "drain_deferred", "id": message.get("id"),
                               "reason": hold.reason, "held_by": hold.value})
                    return None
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
        # Stop the delivery drain (and with it the busy pump) the
        # moment we stop accepting work: it forges completed
        # dispatches back into a sender's thread, and doing that to
        # a process on its way down is exactly what the shutdown
        # path already refuses to allow. `drain_progress` frames
        # take over the liveness duty for the rest of the wait.
        self.liveness_stop.set()
        draining_frame = {
            "event": "draining",
            "id": message.get("id") if only_if_idle else None,
            "pid": os.getpid(),
            "boot_id": self.boot_id,
            "pending": len(pending_at_start),
            "request_ids": pending_at_start,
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
        threading.Thread(
            target=self._drain_deadline_watchdog,
            args=(started,),
            name="harness-serve-drain-deadline",
            daemon=True,
        ).start()
        self._emit_stdio(draining_frame)
        self._close_doors_for_drain(draining_frame, connection)
        threading.Thread(
            target=self._drain_monitor,
            args=(started,),
            name="harness-serve-drain",
            daemon=True,
        ).start()
        return None

    def _close_doors_for_drain(self, draining_frame: dict[str, Any], connection: Any) -> None:
        """Refuse new connections, tell every client, and reclaim the requester's streams.

        New connections are refused from here on BOTH doors (existing ones stay
        up to be told how it ends), and every attached client hears it at the
        same moment the stdio supervisor does."""

        for _lane in (self.socket_server, self.gateway_server, getattr(self, "reverse_lanes", None)):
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
