"""The socket lanes' plumbing: per-connection sinks, disconnect, broadcast, teardown.

Everything here is inert on a stdio-only serve: ``socket_server`` is None, no
connection ever exists, and the stdio path never reaches a branch that touches
it. The serve pushes no whole-frame stream (row
RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL);
its pushes are the per-call feeds in ``agent_runtime.serve``.
"""

from __future__ import annotations

from contextlib import ExitStack
from typing import Any

from agent_runtime.serve_process.frames import _SafeSink

__layer__ = "lanes"

__all__ = ["SubscriptionLanes"]


class SubscriptionLanes:
    """The subscription half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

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
        from agent_runtime.serve_methods import caller_for_connection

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

        from agent_runtime.serve_methods import caller_for_connection

        return caller_for_connection(connection).route_owner()

    def _push_key(self, connection: Any) -> str | None:
        """What this connection's subscriptions are kept and released under; ``None`` for a pipe that takes none."""

        # The host app's own pipe has one too: refused, the phone's Eternia read every list and every agent again
        # each five seconds. MUTATION: name it for every shell and test_only_the_host_apps_own_pipe_is_pushed_to's
        # desktop pipe is subscribed.
        return self._owner_of(connection) if connection is not None or self.shell.pipe_takes_pushes else None

    def _hold_for(self, connection: Any, scope: Any) -> Any:
        """Enter *scope* until *connection* closes. A connection's requests and its close run on its own thread, one
        after the other, so a scope is never entered after its connection was released."""

        return self.connection_holds.setdefault(self._owner_of(connection), ExitStack()).enter_context(scope)

    def _release_subscription(self, connection: Any) -> None:
        """A client left. Unsubscribe it, and do NOTHING else.

        Not a cancellation, not a shutdown, not a state change: the runtime
        outliving its clients is the entire point of the durable service,
        and a disconnect that touched backend state would reintroduce the
        per-client lifecycle ownership this workstream exists to retire.
        """

        key = self._owner_of(connection)
        if connection is not None:
            # MUTATION: skip this and test_your_turns_shell_carries_a_token_the_serve_answers_until_the_turn_ends
            # sees an ended turn's token answered.
            self.turn_requesters.drop(key)
            # MUTATION: skip this and test_a_turn_on_a_saved_local_model sees an ended turn's hold.
            if (held := self.connection_holds.pop(key, None)) is not None:
                held.close()
        listener = getattr(self, "gateway_listener", None)
        if listener:
            listener.release(self._push_key(connection))
        if getattr(self, "_suggestions", None) is not None:
            self._suggestions.release(self._push_key(connection))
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

    def _cancel_owner_queued_requests(self, owner: str) -> int:
        """A Future cancelled before execution cannot have changed durable state."""
        with self.inflight_lock:
            queued = [(key, request, self.inflight_futures.get(key))
                      for key, request in self.inflight.items() if request.owner == owner]
        count = 0
        for key, request, future in queued:
            if future is None or not future.cancel():
                continue  # Already-running mutations remain owned.
            with self.inflight_lock:
                self.inflight.pop(key, None)
                self.inflight_futures.pop(key, None)
            self._emit_safely(request.sink, {"id": request.rid, "event": "exit",
                                           "code": 130, "cancelled": True})
            count += 1
        return count

    def _on_connection_closed(self, connection: Any) -> None:
        """The ONE disconnect path: unsubscribe, then cancel the connection's queued requests.

        Both doors call this rather than ``_release_subscription`` on its
        own, so a lane added later cannot get one half and not the other —
        the same reasoning ``_broadcast_lanes`` is written down with.
        """

        with self.connection_sinks_lock:
            launcher_sink = self.connection_sinks.get(self._owner_of(connection)) if connection is not None else None
        self._release_subscription(connection)
        if (relays := getattr(self, "gateway_relays", None)) is not None:
            relays.closed(connection)
        self._cancel_owner_queued_requests(self._owner_of(connection))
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
            from agent_runtime.app_functions import forget_launcher_connection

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

        for server in (self.socket_server, self.gateway_server, getattr(getattr(self, "reverse_lanes", None), "calls", None)):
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
            gateway, self.gateway_listener = self.gateway_listener, None
            # The calls too: a drained runtime must not keep serving another device over one.
            reverse, self.reverse_lanes = getattr(self, "reverse_lanes", None), None
            lock, self.socket_lock = self.socket_lock, None
            forget_closer, self._forget_line_closer = getattr(self, "_forget_line_closer", None), None
        if forget_closer is not None:
            forget_closer()
        if gateway is not None:
            try:
                gateway.close(reason=reason)
            except Exception:
                pass
        if reverse is not None:
            from agent_runtime.serve_process.reverse_lanes import close_reverse_lanes

            try:
                close_reverse_lanes(reverse, reason)
            except Exception:
                pass
        if server is not None:
            try:
                server.close(reason=reason)
            except Exception:
                pass
        self._stop_session_owner()
        if lock is not None:
            try:
                lock.release()
            except Exception:
                pass
