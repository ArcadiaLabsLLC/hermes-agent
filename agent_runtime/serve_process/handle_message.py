"""The shared dispatcher: ONE op table, N transports.

``sink`` is where a message's answers go (stdout for stdio, the originating
connection for a socket client) and ``connection`` is None on stdio. On stdio
``sink is frames`` and ``connection is None``, so the frames, their order and
the exit codes are the ones the stdio reader loop always produced.

Routing is data (program rule 12): :data:`OP_HANDLERS` maps every op in
:data:`~agent_runtime.serve_process.constants.OPS` (plus the handshake word
``hello``) to one ``_op_*`` method, and a frame naming no known op falls through
to the method lane and then the argv lane — the one boundary left as code.

The op handlers live beside this table by job: :mod:`.handshake` (hello,
version, connections), :mod:`.drain_ops` (drain asks, shutdown) and
:mod:`.request_dispatch` (the method and argv lanes, cancel);
:class:`MessageHandling` composes them and keeps the line parse, ``ping`` and
``stacks``.
"""

from __future__ import annotations

import json
import sys
from types import MappingProxyType
from typing import Any, Callable, Final, Mapping

from agent_runtime.agents import account_said_to_be_out
from agent_runtime.serve import REJECT_ACCOUNT_SIGNED_OUT, parse_request_line
from agent_runtime.serve_process.constants import HELLO_OP, OPS
from agent_runtime.serve_process.drain_ops import DrainOps
from agent_runtime.serve_process.handshake import HandshakeOps
from agent_runtime.serve_process.launcher_supervision import LauncherSupervision
from agent_runtime.serve_process.manifest import _is_gateway, refuse_gateway_denied_op
from agent_runtime.serve_process.request_dispatch import RequestDispatch
from agent_runtime.vocabulary import serve_scope_bound

__layer__ = "lanes"

__all__ = [
    "OP_HANDLERS",
    "MessageHandling",
]


class MessageHandling(HandshakeOps, DrainOps, RequestDispatch):
    """The dispatcher half of :class:`~agent_runtime.serve_process.session.ServeSession`."""

    def _handle_line(self, line: str, sink: Any, *, connection: Any = None) -> str | None:
        try:
            message = parse_request_line(line)
        except json.JSONDecodeError:
            sink.emit(
                {
                    "id": None,
                    "event": "error",
                    "error": "invalid_request",
                    "detail": "request line is not valid JSON",
                }
            )
            return None
        if not isinstance(message, dict):
            sink.emit(
                {
                    "id": None,
                    "event": "error",
                    "error": "invalid_request",
                    "detail": "request must be a JSON object",
                }
            )
            return None
        return self._handle_message(message, sink, connection=connection)

    def _handle_message(
        self, message: dict[str, Any], sink: Any, *, connection: Any = None
    ) -> str | None:
        """Answer one frame. Returns :data:`READER_STOP` to stop the stdio reader.

        Validate-then-dispatch: an op the table knows is answered by its method;
        anything else (no op, or an op this runtime does not carry) is a METHOD
        lane frame or an argv request. Answered bound to this serve's scope: a
        socket connection's reader thread starts with no scope of its own.
        """

        # MUTATION: answer unbound and test_a_socket_frame_is_answered_in_its_serves_scope reddens.
        with serve_scope_bound(self.scope):
            return self._answer_message(message, sink, connection)

    def _answer_message(self, message: dict[str, Any], sink: Any, connection: Any) -> str | None:
        listener = getattr(self, "gateway_listener", None)
        if listener and _is_gateway(connection) and listener.access_unconfirmed:
            connection.close("access_unconfirmed")
            return None
        if _is_gateway(connection) and account_said_to_be_out():
            # Every kind of frame, the chat link's too; the hello says why when it comes again.
            connection.close(REJECT_ACCOUNT_SIGNED_OUT)
            return None
        op = message.get("op")
        handler = OP_HANDLERS.get(op) if isinstance(op, str) else None
        if handler is None:
            return self._handle_request(message, sink, connection)
        if refuse_gateway_denied_op(op, sink, connection):  # the gateway manifest's tuple, enforced at the door
            return None
        return handler(self, message, sink, connection)

    def _op_ping(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        sink.emit(self._busy_frame())


    def _op_stacks(
        self, message: dict[str, Any], sink: Any, connection: Any
    ) -> str | None:
        # Operator diagnostic: dump every thread's stack as
        # stderr frames (hung-request forensics without py-spy).
        import traceback

        for thread_id, frame in sys._current_frames().items():
            sink.emit(
                {
                    "id": None,
                    "event": "stderr",
                    "line": f"--- thread {thread_id} ---",
                }
            )
            for entry in traceback.format_stack(frame):
                for line in entry.rstrip().splitlines():
                    sink.emit(
                        {"id": None, "event": "stderr", "line": line}
                    )
        sink.emit({"event": "stacks_dumped"})
        return None

    def _handle_socket_line(self, line: str, connection: Any) -> None:
        """Every authenticated socket line enters the SHARED dispatcher."""

        self._handle_line(line, self._sink_for(connection), connection=connection)


#: The op table (program rule 12): one method per op, frozen, read by
#: ``_handle_message`` and by nothing else. Its keys are :data:`OPS` — the
#: vocabulary ``ops_manifest`` advertises — plus :data:`HELLO_OP`, the handshake
#: word a socket consumes before this dispatcher exists and that is therefore
#: answered (``unexpected_hello``) but never advertised.
OP_HANDLERS: Final[Mapping[str, Callable[..., str | None]]] = MappingProxyType(
    {
        "cancel": RequestDispatch._op_cancel,
        "connections": HandshakeOps._op_connections,
        "drain": DrainOps._op_drain,
        "drain_if_idle": DrainOps._op_drain_if_idle,
        "drain_for_restart": DrainOps._op_drain_for_restart,
        "hello": HandshakeOps._op_hello,
        "launcher_beat": LauncherSupervision._op_launcher_beat,
        "ping": MessageHandling._op_ping,
        "play_sessions_ack": LauncherSupervision._op_play_sessions_ack,
        "play_sessions_pending": LauncherSupervision._op_play_sessions_pending,
        "shutdown": DrainOps._op_shutdown,
        "stacks": MessageHandling._op_stacks,
        "stop_session_owner": DrainOps._op_stop_session_owner,
        "version": HandshakeOps._op_version,
    }
)


def _guard_op_vocabulary() -> None:
    """Fail at IMPORT when the table and the advertised vocabulary disagree."""

    expected = {*OPS, HELLO_OP}
    if set(OP_HANDLERS) != expected:
        raise RuntimeError(
            "serve op table and OPS vocabulary disagree: "
            f"missing={sorted(expected - set(OP_HANDLERS))} "
            f"extra={sorted(set(OP_HANDLERS) - expected)}"
        )


_guard_op_vocabulary()
