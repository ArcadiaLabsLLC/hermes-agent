"""The serve's handshake and identity ops: who is attached and what they reached.

``hello`` (refused past the socket greeting), ``version``, ``connections`` and
``subscribe`` (refused: no push lane), plus the frames they and the socket
greeting share — ``hello_ok``, the build-mismatch comparison and the
``socket_connections`` table. Composed into
:class:`~hermes_cli.harness_parts.serve.handle_message.MessageHandling`.
"""

from __future__ import annotations

import os
from typing import Any

from hermes_cli.harness_parts.serve.constants import SERVE_SCHEMA_VERSION
from hermes_cli.harness_parts.serve.manifest import _access_block, _is_gateway, _pairing_block, ops_manifest

__layer__ = "lanes"

__all__ = [
    "HandshakeOps",
]


class HandshakeOps:
    """The handshake half of the dispatcher: greeting, version and connection frames."""

    def _op_hello(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        # The socket lane authenticates BEFORE this dispatcher ever
        # sees a line, so a hello arriving here is a second one (or a
        # stdio client speaking the socket handshake at a pipe that
        # needs no handshake). Typed, and never a second auth path.
        sink.emit(
            {
                "event": "error",
                "error": "unexpected_hello",
                "detail": (
                    "this connection is already established; hello is the "
                    "first line of a SOCKET connection only"
                ),
            }
        )
        return None

    def _op_version(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        from agent_runtime.serve import manifest as rpc_manifest

        # Re-askable at any time, and deliberately NOT re-measured:
        # the answer is what code THIS interpreter loaded, which
        # cannot change while it lives. A client comparing against
        # its own install is how "the service is stale" becomes a
        # measurement instead of a theory.
        try:
            version_build = self.shell.version_build()
        except Exception as exc:
            version_build = {
                "commit": None,
                "dirty": None,
                "source": "unknown",
                "reason": f"stamp_failed:{type(exc).__name__}",
                "code_tree": None,
                "code_tree_rule": None,
                "code_tree_reason": f"stamp_failed:{type(exc).__name__}",
                "uv_lock_sha256": None,
                "uv_lock_reason": f"stamp_failed:{type(exc).__name__}",
            }
        sink.emit(
            {
                "event": "version",
                "schema_version": SERVE_SCHEMA_VERSION,
                "pid": os.getpid(),
                "boot_id": self.boot_id,
                # The transport THIS reply came over — honest per
                # connection, and unchanged for every stdio consumer.
                "transport": (
                    "stdio" if connection is None else connection.transport
                ),
                "runtime_root": self.runtime_root,
                # L-h item 3, re-askable like everything else on this
                # reply: a client that attached hours ago must be able
                # to re-read what it is attached to without a restart it
                # cannot cause.
                "service": self.service,
                "starter_pid": self.starter_pid,
                "owner_bound": getattr(self, "parent_pid", None) is not None,
                "build": version_build,
                "auth": self.auth_block,
                # Re-askable like the two blocks above it. Resolved ONCE
                # at boot and echoed, not re-read: an operator rename
                # (``harness gateway id --set-name``) writes the file,
                # but the identity this SESSION greeted with is the one
                # its clients correlate against, and re-reading here
                # would let a frame disagree with the greeting that
                # opened the connection.
                "install": self.install_block,
                "draining": self.drain_state is not None,
                # Additive: what else is attached to this runtime, on
                # the reply a client already asks for.
                "socket": self.socket_block,
                # Re-askable like the socket block above it: a client
                # that reconnects after an operator turned the lane on
                # (or after it failed to come up) must be able to learn
                # that without a restart it cannot cause.
                "gateway": self.gateway_block,
                # The local console's table of every attached client; a
                # device or peer gets no `connections` op, so none here.
                **({} if _is_gateway(connection) else {"connections": self._connections_frame()}),
                # Re-askable, like the build stamp beside it and for the
                # same reason: a durable service outlives the install it
                # was started from, so "which methods does the thing I
                # am attached to actually have" must be answerable at
                # any time, not only at the greeting a client may have
                # read hours ago.
                "rpc": rpc_manifest(),
                # Re-askable for the same reason, and honest about the
                # transport it just came over: ``shutdown`` is in the
                # stdio answer and out of the socket one.
                "ops": ops_manifest(
                    transport=(
                        "stdio" if connection is None else connection.transport
                    ),
                    service=self.service,
                ),
            }
        )
        return None

    def _op_connections(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        sink.emit(self._connections_frame())
        return None

    def _op_subscribe(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        """Every subscribe is refused: the serve carries no push lane.

        The whole-frame stream lane is retired (row
        RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL);
        Eternia reads by call and takes the per-call pushes. A subscribe gets the
        refusal an unknown lane always got, and ``ops.subscribe_lanes`` is empty.
        """

        # MUTATION: join a stream here (or emit a {"type": "hydrate"} frame) and
        # tests/agent_runtime/test_serve_sends_no_frame.py reddens.
        sink.emit(
            {
                "event": "subscribe_denied",
                "lane": message.get("lane", "stream"),
                "reason": "unsupported_lane",
            }
        )
        return None

    def _build_mismatch(self, client_build: Any) -> bool | None:
        """Does the client's build disagree with the code answering it?

        None means NOT COMPARABLE — the client named no build, or this
        runtime could not measure its own. A fabricated ``false`` there
        would answer "you are current" for a runtime that does not know,
        which is exactly the false-all-clear the build stamp exists to
        retire. Prefix comparison so a short hash and a full one agree.
        """

        serve_commit = self.build_block.get("commit")
        if not isinstance(serve_commit, str) or not serve_commit:
            return None
        if not isinstance(client_build, str) or len(client_build.strip()) < 7:
            return None
        claimed = client_build.strip().lower()
        actual = serve_commit.lower()
        return not (
            actual.startswith(claimed) or claimed.startswith(actual)
        )

    def _hello_ok_frame(self, message: dict[str, Any], connection: Any) -> dict[str, Any]:
        """The version handshake, enforced end to end at the door."""
        from agent_runtime.serve import manifest as rpc_manifest

        from agent_runtime.serve import HELLO_CONTRACT_VERSION

        return {
            "event": "hello_ok",
            "pid": os.getpid(),
            "boot_id": self.boot_id,
            # L-h item 3. The socket greeting is the ONLY frame an
            # attach-first client reads, so this is where it learns that
            # what it just attached to is a durable service rather than
            # somebody else's stdio child.
            "service": self.service,
            "starter_pid": self.starter_pid,
            # The frame-protocol contract this service speaks. A client that
            # does not recognise it must not proceed on hope.
            "contract": SERVE_SCHEMA_VERSION,
            # Restated from ``server_hello`` so a client that reconnects and
            # reads only the reply still learns which handshake it just
            # completed.
            "hello_contract": HELLO_CONTRACT_VERSION,
            "schema_version": SERVE_SCHEMA_VERSION,
            # Which DOOR this client came through, read off the connection
            # rather than written as a constant. It was "socket" when there
            # was one listener; a device reading "socket" here would be told
            # it is on the local lane, and `ops` below would then advertise
            # a verb this connection is refused.
            "transport": connection.transport,
            "connection": connection.key,
            # D12 — the address this client actually REACHED, read off the
            # accepting socket's own ``getsockname()`` rather than off any
            # candidate list. Every other address this install offers is an
            # inference; this one is a measurement, and it is the only one
            # that already proved a packet got through. Absent when the
            # socket could not answer or the bind is not a dialable
            # address — never a fabricated `0.0.0.0`, which is the thing
            # R-D1 spent a wave removing from every payload.
            **(
                {"reached_at": dict(connection.reached_at)}
                if isinstance(getattr(connection, "reached_at", None), dict)
                else {}
            ),
            "runtime_root": self.runtime_root,
            "build": self.build_block,
            # The socket greeting's half of the install identity. A socket
            # client never reads ``ready``, and from Stage 1 a REMOTE client
            # reads nothing else — which install it just reached has to be
            # answerable from the handshake it already performs, not from a
            # ``runtime_root`` path that means nothing on another machine.
            "install": self.install_block,
            # Visible, never fatal: a client on other code still gets to
            # work, and now KNOWS it is talking to a different build.
            "build_mismatch": self._build_mismatch(connection.client_build),
            "draining": self.drain_state is not None,
            # The socket's half of the method-lane advertisement. A socket
            # client never reads ``ready`` (that frame goes to the stdio
            # owner), so without this it could only learn the method set by
            # asking ``version`` — one extra round trip on every connect,
            # for something the handshake it already performs can carry.
            "rpc": rpc_manifest(),
            # Same argument, the OP lane's half — and the place the
            # advertisements differ per door: ``shutdown`` is refused on
            # both sockets, and ``drain`` additionally on the gateway one.
            # A device learns what it may ask by MEMBERSHIP rather than by
            # trying and reading an error.
            "ops": ops_manifest(
                transport=connection.transport, service=self.service
            ),
            # What the SECOND door is doing, on the greeting a client
            # already reads. For a device this is the lane it is standing
            # on; for the local launcher it is the answer to "is this
            # install reachable from my phone", which nothing else on this
            # frame can give it.
            "gateway": self.gateway_block,
            # The ONE frame in this lane that ever carries a secret, and it
            # carries it exactly once: the credential a pairing code was
            # just redeemed for. Read-and-CLEAR, so the value is gone from
            # the connection before this function returns and cannot reach
            # `payload()`, a log line, or a second reply. Absent on every
            # other handshake, which is every handshake after the first.
            **_pairing_block(connection),
            # "Allow access" (RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-…), for a device or peer only:
            # the hello is admitted either way, and this says whether its calls will be answered.
            **_access_block(connection),
        }

    def _connections_frame(self) -> dict[str, Any]:
        # S2c (R-S2-8). One stat on a read this frame was making anyway.
        # The serve is the process that NOTICES an external write because it
        # is the one that reads repeatedly; a fresh CLI process seeds on its
        # first read and emits nothing, having no baseline to claim a change
        # against.
        if self.store_root_path is not None:
            try:
                from agent_runtime.devices import note_peer_store_read

                note_peer_store_read(self.store_root_path)
            except Exception:
                pass
        payload: dict[str, Any] = {"event": "socket_connections", "boot_id": self.boot_id}
        with self.lane_lock:
            server = self.socket_server
        if server is None:
            payload["enabled"] = False
            payload["socket"] = self.socket_block
            payload["count"] = 0
            payload["connections"] = []
        else:
            payload["enabled"] = True
            payload.update(server.connections_payload())
        with self.lane_lock:
            gateway = self.gateway_server
        # The gateway lane gets its OWN sub-block rather than having its
        # rows merged into the list above, and the reason is that the
        # top-level keys are per-listener facts: `port`, `host`, `count`,
        # `max_connections`, `rejected_by_reason`. Merged, every one of them
        # would answer for two listeners at once and none of them would say
        # which. Additive and absent-when-off, so every existing consumer of
        # this frame reads exactly the shape it was written against.
        if gateway is not None:
            payload["gateway"] = {
                "enabled": True,
                **gateway.connections_payload(),
            }
        else:
            payload["gateway"] = {"enabled": False, "outcome": self.gateway_block.get("outcome")}
        return payload
