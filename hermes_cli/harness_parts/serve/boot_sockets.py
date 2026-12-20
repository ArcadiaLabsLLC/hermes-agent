"""The serve's sockets at boot: the loopback lane (or the embedded serve's call door), the gateway
lane, and the discussion service bound beside them.

The lane is bound BEFORE the registry row and the ``ready`` frame, so both carry the real port;
accepting starts later, once the request pool exists (``ServeSession._start_loopback``). The one boot
step that is not best effort lives here: a ``--service`` that lost the per-root ownership race
serves nothing (``_leave_as_losing_service``).
"""

from __future__ import annotations

import errno
import os
from typing import Any

from hermes_cli.harness_parts.serve.constants import SERVE_SCHEMA_VERSION
from hermes_cli.harness_parts.serve.gateway_listener import (
    gateway_block_when_no_listener,
)


__layer__ = "lanes"

__all__ = ["SocketBoot"]


def _door_failure(exc: BaseException) -> str:
    """Why the call door did not bind: ``path_too_long``, the errno's name, else the type."""

    if isinstance(exc, OSError):
        # CPython refuses an over-long AF_UNIX path before the syscall, with no errno.
        if exc.errno is None and "path too long" in str(exc):
            return "path_too_long"
        if exc.errno is not None and exc.errno in errno.errorcode:
            return errno.errorcode[exc.errno]
    return type(exc).__name__


class SocketBoot:
    """The socket half of :class:`~hermes_cli.harness_parts.serve.session.ServeSession`'s boot."""

    def _boot_socket_lane(self) -> int | None:
        """Bind the loopback lane when asked. Returns an exit code only when a
        ``--service`` starter lost the ownership race and must serve nothing."""

        # 3. THE TRANSPORT (slice 3). One serve per root owns the socket lane,
        #    decided by an OS-held exclusive lock rather than by who booted
        #    first: two serves against one root is a real, ordinary concurrency
        #    (a launcher restart overlaps its replacement), and "connect to the
        #    service for root X" must have exactly one answer. The loser keeps
        #    serving stdio and SAYS so on the ready frame — a socket that
        #    silently never came up is indistinguishable from one that is
        #    broken.
        #
        #    Bound here, BEFORE the registry entry and the ready frame, so both
        #    can carry the real port; accepting starts later, once the request
        #    pool exists (see ``start_accepting`` below). A client that connects
        #    in between waits in the listen backlog, which is what a backlog is
        #    for.
        self.socket_block: dict[str, Any] = {"outcome": "disabled"}
        self.socket_transport = "stdio"
        if self.shell.kind == "embedded" and self.store_root_path is not None:
            self._boot_call_door()
            return None
        if not (self.socket_lane and self.store_root_path is not None):
            return None
        try:
            from agent_runtime.serve import SocketOwnerLock

            # ``log`` is what makes R-L2's takeover an OPERATOR-visible
            # event rather than a field on a frame nobody kept: the
            # ``serve_socket_owner_takeover`` line lands on the same service
            # log as ``serve_instances_pruned``, correlatable by boot_id
            # against this boot's ready frame.
            self.socket_lock = SocketOwnerLock(self.store_root_path, log=self._service_log)
            lock_result = self.socket_lock.acquire()
            if lock_result.acquired:
                self._open_socket_lane(lock_result)
                return None
            self.socket_block = lock_result.payload()
            if self.service:
                return self._leave_as_losing_service(lock_result)
        except Exception as exc:
            # A transport that failed to come up must not take the runtime
            # with it: stdio still works, and the typed outcome is how an
            # operator learns the socket did not.
            try:
                if self.socket_lock is not None:
                    self.socket_lock.release()
            except Exception:
                pass
            self.socket_server = None
            self.socket_lock = None
            self.socket_block = {"outcome": f"error:{type(exc).__name__}"}
        return None

    def _boot_embedded_discussions(self) -> None:
        """An embedded serve's host app is its only method client and it has no loopback lane
        (its one socket is the call door): bind the discussion service here, where a daemon
        binds it with its loopback lane."""

        if (self.shell.kind != "embedded" or self.store_root_path is None
                or not self.install_block.get("install_id")):
            return
        self._bind_discussion_owner("in the embedded serve")

    def _bind_discussion_owner(self, where: str) -> None:
        """Bind the discussion service (Intelligence Chat's ``runtime.discussion.*``), fail-open: a store
        that cannot bind must not take the ordinary chat lane down. The daemon binds it with its socket
        lane, the embedded serve at boot — one method, so neither misses it
        (RT-PHONE-DISCUSSION-SERVICE-NOT-BOUND-IN-THE-APP). The profile-scoped conversation owner that
        was bound beside it is retired (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT)."""

        import logging as _owner_logging

        if self.discussion_owner is not None:
            return  # this serve holds its one service already
        try:
            from agent_runtime.discussions import bind_discussions
            from agent_runtime.install_roots import get_hermes_head_home
            from agent_runtime.prompt_observability import chat_context_fill
            from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
            self.discussion_owner = bind_discussions(
                self.store_root_path, get_hermes_head_home(), self.install_block["install_id"],
                feed=DISCUSSION_SUBSCRIPTIONS, context_fill=chat_context_fill)
        except Exception:
            _owner_logging.getLogger(__name__).warning(
                "discussion runtime unavailable %s; ordinary chat remains enabled", where, exc_info=True)

    def _open_socket_lane(self, lock_result: Any) -> None:
        """This serve won the per-root lock: bind the lane and advertise it."""

        from agent_runtime.install_roots import runs_here
        from agent_runtime.serve import read_token as _read_serve_token
        from agent_runtime.serve import SOCKET_HOST
        from agent_runtime.serve import ServeSocketServer, caller_may_send_pictures

        from hermes_cli.harness_parts.serve.reverse_lanes import reverse_handoff

        if runs_here("agent_runtime.providers.local_llama"):
            from agent_runtime.providers import bind_local_llama
            from agent_runtime.store import harness_root_config_path

            bind_local_llama(self.store_root_path, harness_root_config_path())
            self.local_llama_bound_root = self.store_root_path
        # A corrupt optional discussion store must not take the
        # ordinary native socket/chat lane down with it.
        self._bind_discussion_owner("on the socket lane")
        store_root_path = self.store_root_path
        self.socket_server = ServeSocketServer(
            store_root_path,
            boot_id=self.boot_id,
            # Bound methods of this session: the pool and the drain state they
            # need exist by the time the accept loop can call them, which is
            # after ``start_accepting`` — the same reason the closures these
            # replaced were safe to hand over late-bound.
            dispatch_line=self._handle_socket_line,
            may_send_pictures=caller_may_send_pictures,
            hello_payload=self._hello_ok_frame,
            # THIS root's secret, read per handshake and used as an
            # HMAC key over a per-connection nonce. It is the key
            # and never the message, so nothing derived from it and
            # put on the wire discloses it — which is the whole
            # reason the hello stopped carrying the token at all.
            token_provider=lambda: _read_serve_token(store_root_path),
            frame_contract=SERVE_SCHEMA_VERSION,
            on_disconnect=self._on_connection_closed,
            log=self._service_log,
            # The owner's attach to a paired phone's reverse lane (``reverse_attach``).
            handoff=reverse_handoff(self),
        )
        port = self.socket_server.bind()
        self._socket_identity = {
            "pid": os.getpid(), "boot_id": self.boot_id, "host": SOCKET_HOST, "port": port,
            "started_at": self.socket_server.started_at, "store_root": self.runtime_root,
        }
        self.socket_lock.publish_owner({**self._socket_identity, "gateway": {"outcome": "pending"}})
        self.socket_transport = "stdio+socket"
        self.socket_block = {
            "outcome": "listening",
            "host": SOCKET_HOST,
            "port": port,
            "started_at": self.socket_server.started_at,
        }
        # R-L2. Present only when this boot inherited a PROVEN-dead
        # owner's lane, which makes it the receipt for a recovered
        # restart: a launcher that respawned a serve and sees
        # ``took_over_from`` naming the pid it killed knows the
        # replacement is the socket owner, rather than inferring it
        # from the absence of ``lock_held_by``.
        if lock_result.took_over_from is not None:
            self.socket_block["took_over_from"] = lock_result.took_over_from
            self.socket_block["owner_started_at"] = lock_result.owner_started_at

    def _boot_call_door(self) -> None:
        """Open the embedded serve's call door; a door that fails says so and takes nothing down."""

        try:
            self._open_call_door()
        except Exception as exc:
            server, self.socket_server = self.socket_server, None
            if server is not None:
                try:
                    server.close(reason="call_door_failed")
                except Exception:
                    pass
            self.socket_block = {"outcome": f"error:{_door_failure(exc)}"}

    def _open_call_door(self) -> None:
        """The embedded (phone) serve's one socket: the CALL DOOR, a file in its store root.

        Owner 2026-11-26 "Option 2, private door". On a phone the store root is inside the
        app's own private folder, so only the app's user can open the file (mode 0600), and
        the root token's hello still guards it. The hello hook is the loopback lane's own
        (``reverse_handoff``), so ``_is_machine_owner`` and ``call.bridge`` take the owner's
        ``call_attach`` here unchanged; every other line is refused (``refuse_door_line``):
        the phone's method lane stays the embedded link. No per-root owner lock: the phone
        wheel switches ``serve_socket.owner_lock`` off and an app runs one embedded serve per
        process (``EmbeddedServe.start``); the bind itself replaces only a leftover file no
        live engine answers on (``ServeSocketServer._bind_file``). Nothing is published: a
        phone's Eternia reads the path off the ready frame's ``socket`` block.

        The file sits in the folder the host names (``call_door_dir``, the app folder), else in
        the store root: an AF_UNIX path holds at most 107 bytes, and a phone's account store
        root (``<app>/hermes-namespaces/<id>/agent-runtime``) is deeper than that, so a door
        there never bound. The token still comes from the store root.
        """

        from agent_runtime.serve import read_token as _read_serve_token
        from agent_runtime.serve import (
            ServeSocketServer,
            call_door_path,
            caller_may_send_pictures,
            refuse_door_line,
        )

        from hermes_cli.harness_parts.serve.reverse_lanes import reverse_handoff

        store_root_path = self.store_root_path
        # MUTATION: bind in ``store_root_path`` again and test_pair_call's "the
        # call door binds when the store root is deeper than an AF_UNIX path holds" reads
        # ``error:path_too_long``.
        door = call_door_path(self.call_door_dir or store_root_path)
        self.socket_server = ServeSocketServer(
            store_root_path,
            path=door,
            boot_id=self.boot_id,
            dispatch_line=refuse_door_line,
            may_send_pictures=caller_may_send_pictures,
            hello_payload=self._hello_ok_frame,
            token_provider=lambda: _read_serve_token(store_root_path),
            frame_contract=SERVE_SCHEMA_VERSION,
            on_disconnect=self._on_connection_closed,
            log=self._service_log,
            handoff=reverse_handoff(self),
        )
        self.socket_server.bind()
        self.socket_block = {
            "outcome": "listening",
            "path": str(door),
            "started_at": self.socket_server.started_at,
        }

    def _leave_as_losing_service(self, lock_result: Any) -> int:
        """Name the winner and exit 0: a ``--service`` that lost the race serves NOTHING.

        L-h item 2, and F1's explicit requirement. A stdio serve that loses this
        lock has a job to do and keeps doing it — that is the pre-existing
        contract and it is untouched. A SERVICE that lost it does not: it was
        asked to be "the runtime for this root", there already is one, and the
        only thing it could do by carrying on is become a second execution
        process against the same store — an extra stdio executor nobody
        discovers, nobody drains, and nobody knows to stop. So it names the
        winner and leaves, before the request pool, the registry row and the
        ready frame exist, which is what "serves nothing" means literally.

        Exit code 0: losing this race is the ORDINARY outcome of two starters (a
        launcher that respawned, two launchers on one machine), and the caller's
        next act is to re-read the registry and attach to the winner — RL-4. A
        nonzero code would read as "the runtime failed to start" for a root that
        has a healthy runtime.

        Both a FRAME and a service-log line, because the two have different
        audiences and either can be the only one present: a launcher that
        spawned us over pipes reads the frame, and a launcher that spawned us
        DETACHED (which is the normal case — RL-2) has no stdout to read at all.
        """

        from agent_runtime.serve import read_socket_owner

        try:
            owner_record = read_socket_owner(self.store_root_path)
        except Exception:
            owner_record = {}
        owner_port = owner_record.get("port")
        exists = {
            "event": "serve_owner_exists",
            # The WINNER's pid, from the sidecar — not ours.
            "pid": lock_result.pid,
            "port": owner_port if isinstance(owner_port, int) else None,
            "boot_id": self.boot_id,
            "starter_pid": self.starter_pid,
            "runtime_root": self.runtime_root,
            "owner_started_at": lock_result.owner_started_at,
            "socket": self.socket_block,
        }
        self._service_log(exists)
        self.frames.emit(exists)
        try:
            self.socket_lock.release()
        except Exception:
            pass
        return 0

    @property
    def gateway_block(self):
        owner = self.gateway_listener
        return owner.block if owner else self._inactive_gateway_block

    @property
    def gateway_server(self):
        owner = self.gateway_listener
        return owner.server if owner else None

    def _boot_gateway_lane(self) -> None:
        from functools import partial

        from agent_runtime.devices import with_capabilities
        from agent_runtime.peer_calls import authenticate_hello
        from agent_runtime.serve import GatewayListener, caller_may_send_pictures
        from hermes_cli.harness_parts.serve import gateway_listener
        from hermes_cli.harness_parts.serve.reverse_lanes import reverse_handoff

        if (self.socket_server is None or self.socket_server.path is not None
                or self.socket_lock is None or self.store_root_path is None):
            self._inactive_gateway_block = with_capabilities(gateway_block_when_no_listener(
                self.socket_block, root_resolved=self.store_root_path is not None,
            ))
            return
        publish = self.socket_lock.publish_owner
        self.gateway_listener = GatewayListener(
            self.store_root_path, boot_id=self.boot_id, install=self.install_block,
            publish=lambda entry: publish({**self._socket_identity, "gateway": entry}),
            dispatch_line=self._handle_socket_line, hello_payload=self._hello_ok_frame,
            may_send_pictures=caller_may_send_pictures,
            on_disconnect=self._on_connection_closed, log=self._service_log,
            frame_contract=SERVE_SCHEMA_VERSION, handoff=reverse_handoff(self),
            authenticator=partial(authenticate_hello, self.store_root_path),
        )
        self.gateway_listener.boot(gateway_listener.gateway_listen_config)
