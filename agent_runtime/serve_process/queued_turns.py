"""The serve's half of the busy-root send queue: stream a queued turn like a sent one.

A directly sent turn streams on its own request: every line the handler prints —
the protocol-v2 chat frames, then ``chat.final`` — reaches the requester as
``{"id": <rid>, "event": "line", "line": ...}``, and the request ends with
``{"id": <rid>, "event": "exit", "code": ...}``. A queued turn
(``agent_runtime.chat_turn.engine.chat_root_send_runner``) has no request left: its own ended with
the "queued" answer. So it runs under a request id of its own,
``queued:<client_message_id>``, and its frames — the same frames, through the
same stdout proxy — go out on the CONTROL channel the settle push uses (the stdio
frame writer when a launcher reads it, and a broadcast to every authenticated
loopback connection). The chat frames carry ``client_message_id`` / ``turn_id``,
which is what ties them to the message the launcher shows as queued.
Contract: ``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``.
"""

from __future__ import annotations

import contextlib
from typing import Any, Iterator

from agent_runtime.serve_process.frames import _request_id, _request_sink

__layer__ = "lanes"

__all__ = ["QueuedTurnStream", "queued_turn_runner_policy"]


class _ControlSink:
    """A request sink whose frames go out on the serve's control channel, and to the
    paired device that sent the send (``queued_turn_origin.queued_turn_peer``)."""

    __slots__ = ("_peer", "_session")

    def __init__(self, session: Any, peer: Any = None) -> None:
        self._session = session
        self._peer = peer

    def emit(self, frame: dict[str, Any]) -> None:
        """The control channel: stdio when a launcher can be reading it (not detached, not ``--service``,
        whose stdio is the launcher's ``DEVNULL``) and a broadcast to every socket connection. The gateway
        door is excluded on purpose; the paired device that sent the send is told directly."""

        session = self._session
        if not session.service and not getattr(session.frames, "detached", False):
            try:
                session.frames.emit(frame)
            except Exception:
                pass
        with session.lane_lock:
            server = session.socket_server
        if server is not None:
            try:
                server.broadcast(frame)
            except Exception:
                pass
        if self._peer is not None:
            self._peer.emit(frame)


class QueuedTurnStream:
    """One queued turn's stream: its request id, its sink, its terminal frames, and the
    ``TurnRequest`` the turn runs as (set once the stream's frames are bound)."""

    def __init__(self, session: Any, rid: str, peer: Any = None) -> None:
        self.session = session
        self.rid = rid
        self.sink = _ControlSink(session, peer)
        self.request: Any = None

    def finish(self, exit_code: int, payload: dict | None) -> None:
        # The handler hands its terminal payload to the door's sink instead of
        # printing it, so ``chat.final`` is printed here — through the same
        # proxy, in this request's context — exactly once.
        if isinstance(payload, dict):
            from agent_runtime.chat_turn import emit_chat_final

            emit_chat_final(payload)
        self.session.stdout_proxy.flush_request(self.rid)
        self.session.stderr_proxy.flush_request(self.rid)
        self.sink.emit({"id": self.rid, "event": "exit", "code": int(exit_code)})


@contextlib.contextmanager
def _queued_turn_stream(session: Any, entry: Any) -> Iterator[QueuedTurnStream]:
    from agent_runtime.chat_turn import TurnRequest, queued_request_id
    from agent_runtime.app_functions import bind_launcher_link, reset_launcher_link
    from agent_runtime.serve_process.queued_turn_origin import queued_turn_link, queued_turn_peer, send_origin

    rid = queued_request_id(entry.client_message_id)
    stream = QueuedTurnStream(session, rid, queued_turn_peer(session, entry))
    rid_token = _request_id.set(stream.rid)
    sink_token = _request_sink.set(stream.sink)
    link_token = bind_launcher_link(queued_turn_link(session, entry))
    try:
        # Read after the binding, so the turn's request is exactly what the turn used to read from it.
        stream.request = TurnRequest(stream.rid, send_origin())
        yield stream
    finally:
        reset_launcher_link(link_token)
        _request_sink.reset(sink_token)
        _request_id.reset(rid_token)


def _work_settled(session: Any, entry: Any, exit_code: int, payload: dict | None) -> None:
    from agent_runtime.running_work import reply_to_sender

    # An agent request's turn: its answer goes back to the sender as one queued reply.
    # MUTATION: drop this call and test_a_request_reaches_its_target_and_its_reply_reaches_the_sender_once reddens.
    if reply_to_sender(entry, exit_code, payload):
        return
    # A platform message's turn: its reply goes back to the platform's chat.
    lane = getattr(session, "messaging_lane", None)
    if lane is not None:
        lane.settled(entry, exit_code, payload)


def queued_turn_runner_policy(session: Any) -> Any:
    """The runner policy a serve starts its queued-send runner with.

    ``on_settle`` answers an agent request's settle with its reply to the sender, and a platform message's with
    its reply to that platform's chat (``session.messaging_lane``, read at settle time). While chats run on
    the session owner its pass answers agent requests there instead, settles what Work runs left there, and runs a
    realm re-key that waited for any of them.
    """

    from agent_runtime.chat_turn import RunnerPolicy
    from agent_runtime.agent_requests import settle_requests
    from agent_runtime.realm_rekey import retry_owed_rekeys
    from agent_runtime.work import engine_hooks, settle_runs

    boards = engine_hooks()

    def owed(in_background: Any) -> None:
        settle_requests(in_background)
        settle_runs(**boards)
        retry_owed_rekeys(in_background)

    return RunnerPolicy(
        stream=lambda entry: _queued_turn_stream(session, entry),
        on_settle=lambda entry, exit_code, payload: _work_settled(session, entry, exit_code, payload),
        on_owner=owed,
    )
