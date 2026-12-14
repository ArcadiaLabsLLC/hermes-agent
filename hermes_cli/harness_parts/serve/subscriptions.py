"""The socket lanes' plumbing: per-connection sinks, disconnect, broadcast, teardown.

Everything here is inert on a stdio-only serve: ``socket_server`` is None, no
connection ever exists, and the stdio path never reaches a branch that touches
it. The serve pushes no whole-frame stream (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL);
its pushes are the per-call feeds in ``agent_runtime.serve``.
"""

from __future__ import annotations

from typing import Any

from hermes_cli.harness_parts.serve.frames import _SafeSink

__layer__ = "lanes"

__all__ = ["SubscriptionLanes"]


class SubscriptionLanes:
    """The subscription half of :class:`~hermes_cli.harness_parts.serve.session.ServeSession`."""

    def _emit_safely(self, sink: Any, frame: dict[str, Any]) -> None:
        try:
            sink.emit(frame)
        except Exception:
            pass

    def _sink_for(self, connection: Any) -> Any:
        """The STABLE per-connection request sink.

        Stable matters twice: the partial-line buffers in
        ``_LineFrameProxy`` are keyed on the sink's identity, and a sink
        rebuilt per line would split one handler's output across two
        buffers mid-line.
        """

        if connection is None:
            return self.frames
        owner = self._owner_of(connection)
        with self.connection_sinks_lock:
            sink = self.connection_sinks.get(owner)
            if sink is not None and not self._sink_routes_to(sink, connection, owner):
                # The check before a reply leaves: the cached sink wraps ANOTHER connection, or
                # one whose route owner is not this one's. Never hand it out; this one gets its own.
                self._log_route_mismatch(connection, sink)
                sink = None
            if sink is None:
                sink = _SafeSink(connection)
                self.connection_sinks[owner] = sink
            return sink

    def _sink_routes_to(self, sink: Any, connection: Any, owner: str) -> bool:
        held = getattr(sink, "_target", None)
        return held is connection and self._owner_of(held) == owner

    def _log_route_mismatch(self, connection: Any, sink: Any) -> None:
        from agent_runtime.chat_tools import caller_for_connection

        held = getattr(sink, "_target", None)
        asking, holding = caller_for_connection(connection), caller_for_connection(held)
        self._service_log(
            {
                "event": "serve_reply_route_mismatch",
                "boot_id": getattr(self, "boot_id", None),
                "asking_owner": asking.route_owner(),
                "asking": asking.describe(),
                "cached_owner": None if held is None else holding.route_owner(),
                "cached": None if held is None else holding.describe(),
            }
        )

    def _owner_of(self, connection: Any) -> str:
        """The connection's routing key: :meth:`RpcCaller.route_owner`, the ONE writer of its format."""

        from agent_runtime.chat_tools import caller_for_connection

        return caller_for_connection(connection).route_owner()

    def _release_subscription(self, connection: Any) -> None:
        """A client left. Unsubscribe it, and do NOTHING else.

        Not a cancellation, not a shutdown, not a state change: the runtime
        outliving its clients is the entire point of the durable service,
        and a disconnect that touched backend state would reintroduce the
        per-client lifecycle ownership this workstream exists to retire.
        """

        key = self._owner_of(connection)
        if getattr(self, "_suggestions", None) is not None:
            self._suggestions.release(None if connection is None else key)
        # S2d's lane is namespaced away from both of the above for the same
        # reason the office lane is, so a departing connection would
        # otherwise leave a sink the fan-out keeps writing to — which is how
        # a push registry starts holding a dead socket open.
        from agent_runtime.serve import release_peer_directory

        release_peer_directory(key)
        from agent_runtime.serve import release_all as _release_workspace_feeds

        _release_workspace_feeds(key)
        if connection is not None:
            with self.connection_sinks_lock:
                self.connection_sinks.pop(key, None)

    def _reclaim_abandoned_streams(self, connection: Any) -> int:
        """Cancel the departed connection's infinite ``harness stream``.

        THE POOL IS FOUR WORKERS WIDE and ``harness stream`` is an argv
        request that never returns, so every abandoned one is a worker
        permanently gone. The ``cancel`` op's own comment says what that
        costs — "otherwise four watchdog cycles exhaust the entire serve
        pool with abandoned streams" — and until now the ONLY thing that
        set the event was that op, sent by a launcher that came BACK. A
        client that simply died, or a socket session that closed, left its
        stream running forever, and the next argv request queued behind a
        pool with no free worker and emitted nothing at all. That is the
        measured 2026-08-27 shape: >120s of zero frames for a ``characters
        list``, the identical argv answered in ~6s on a later connection.
        ``agent_runtime.serve.socket.request_control`` already states this as the
        contract — the stream handler "must release its worker when its
        consumer disconnects" — and nothing implemented the disconnect half.

        Deliberately narrower than ``_release_subscription``'s "do NOTHING
        else", and not a softening of it: that rule is about BACKEND state
        surviving its clients, which is the whole durable-service premise.
        This touches no backend state. It reclaims a worker that is
        producing frames for a socket nobody is reading, and it reclaims it
        for exactly the one request shape the cancel path already calls the
        sole safe cooperative exception — read-only, infinite, with a
        polled seam. Chat turns and every mutation are untouched: they stay
        uninterruptible, because a half-applied mutation is worse than a
        held worker and a killed turn is lost recording.
        """

        if connection is None:
            return 0
        return self._cancel_standing_streams(self._owner_of(connection), connection)

    def _reclaim_stdio_streams(self) -> int:
        """The stdio consumer is gone (EOF, or its ``shutdown`` order): cancel ITS streams.

        The same reclaim a closed socket gets, for the inherited pipe. Without it an
        ending serve joined the stdio launcher's own standing ``harness stream``
        forever — the stuck worker of the 2026-09-26 wedge.
        """

        return self._cancel_standing_streams(self._owner_of(None), None)

    def _cancel_standing_streams(self, owner: str, connection: Any) -> int:
        with self.inflight_lock:
            abandoned = [
                request
                for request in self.inflight.values()
                if request.is_runtime_stream and request.owner == owner
            ]
        for request in abandoned:
            request.cancel_event.set()
        if abandoned:
            self._service_log(
                {
                    "event": "serve_stream_worker_reclaimed",
                    "boot_id": self.boot_id,
                    "connection": owner,
                    "client": getattr(connection, "client", None),
                    "request_ids": sorted(item.rid for item in abandoned),
                }
            )
        return len(abandoned)

    def _cancel_owner_queued_requests(self, owner: str) -> int:
        """A Future cancelled before execution cannot have changed durable state."""
        with self.inflight_lock:
            queued = [(key, request, self.inflight_futures.get(key))
                      for key, request in self.inflight.items() if request.owner == owner]
        count = 0
        for key, request, future in queued:
            if future is None or not future.cancel():
                continue  # Already-running mutations and chat turns remain owned.
            if request.turn_request_id:
                from agent_runtime.chat_turn import settle_chat_turn
                from agent_runtime.install_roots import process_home_scope
                with process_home_scope(self.serve_request_home, head_home=getattr(self, "serve_head_home", None)):
                    settle_chat_turn(turn_request_id=request.turn_request_id, exit_code=130)
            with self.inflight_lock:
                self.inflight.pop(key, None)
                self.inflight_futures.pop(key, None)
            if request.accepted is not None:
                request.accepted.release()
            request.cancel_event.set()
            self._emit_safely(request.sink, {"id": request.rid, "event": "exit",
                                           "code": 130, "cancelled": True})
            count += 1
        return count

    def _on_connection_closed(self, connection: Any) -> None:
        """The ONE disconnect path: unsubscribe, then reclaim the worker.

        Both doors call this rather than ``_release_subscription`` on its
        own, so a lane added later cannot get one half and not the other —
        the same reasoning ``_broadcast_lanes`` is written down with.
        """

        with self.connection_sinks_lock:
            launcher_sink = self.connection_sinks.get(self._owner_of(connection)) if connection is not None else None
        self._release_subscription(connection)
        self._cancel_owner_queued_requests(self._owner_of(connection))
        self._reclaim_abandoned_streams(connection)
        # Launcher supervision: the connection that last beat closing is a "drop", not a crash.
        # Read as an attribute so this lane stays usable without the supervision mixin.
        watchdog = getattr(self, "launcher_watchdog", None)
        if watchdog is not None:
            watchdog.connection_closed(connection)
        if launcher_sink is not None:
            # Stage 7: the Launcher that answered app functions on this sink is
            # gone — drop its cached tool list and fail its open requests now
            # rather than at the call timeout; a reconnect lists afresh and
            # never inherits a request.
            from agent_runtime.console import forget_launcher_connection

            forget_launcher_connection(launcher_sink)

    def _broadcast_lanes(self, frame: dict[str, Any]) -> None:
        """Tell every attached client, on whichever door it came through.

        One call site per announcement rather than two, because the failure
        mode of two is silent and asymmetric: a drain that reached the
        loopback launcher and not the paired phone leaves the phone waiting
        on a runtime that has gone, and nothing anywhere says so. Every
        broadcast in this loop goes through here, so a lane added later is
        added once.
        """

        for server in (self.socket_server, self.gateway_server, getattr(self, "reverse_lanes", None)):
            if server is None:
                continue
            try:
                server.broadcast(frame)
            except Exception:
                pass

    def _close_socket_lane(self, reason: str) -> None:
        """Close every connection and release the ownership lock.

        Idempotent and never raises: it runs on the drain path, the
        shutdown path, and the EOF path, and any of them may be second.
        """

        # The swaps happen together, under the lock, and NOTHING
        # slow happens while it is held: whoever takes a handle owns
        # closing it, and a second caller gets None and does nothing.
        with self.lane_lock:
            server, self.socket_server = self.socket_server, None
            # The gateway listener is swapped under the SAME lock and by the
            # same closer. It has no lock and no registry entry of its own —
            # it is the loopback lane's dispatcher answering on a second
            # door — so a teardown that closed one and not the other would
            # leave a runtime that has drained still accepting devices.
            gateway, self.gateway_server = self.gateway_server, None
            # The reverse lanes too: a drained runtime must not keep serving a computer
            # over a lane it dialled, or keep a phone's lane parked.
            reverse, self.reverse_lanes = getattr(self, "reverse_lanes", None), None
            lock, self.socket_lock = self.socket_lock, None
        if gateway is not None:
            try:
                gateway.close(reason=reason)
            except Exception:
                pass
        if reverse is not None:
            from hermes_cli.harness_parts.serve.reverse_lanes import close_reverse_lanes

            try:
                close_reverse_lanes(reverse, reason)
            except Exception:
                pass
        if server is not None:
            try:
                server.close(reason=reason)
            except Exception:
                pass
        if lock is not None:
            try:
                lock.release()
            except Exception:
                pass
