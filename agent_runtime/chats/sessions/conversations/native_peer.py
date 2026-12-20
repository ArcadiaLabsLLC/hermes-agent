"""The RPC half a native conversation worker peer shares: bounded frames, pending calls, replies and events.

:class:`PeerCore` is what :class:`~.in_process_peer.InProcessPeer` builds on; no subprocess peer remains.
"""
from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import Future, TimeoutError

from agent_runtime.chats.sessions.conversations.model import ConversationError, ConversationRefusal

__layer__ = "lanes"
MAX_FRAME_BYTES = 8 * 1024 * 1024


def encode_frame(frame: dict) -> bytes:
    """One wire line; a frame over the bound is refused before it is sent."""
    encoded = json.dumps(frame, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"
    if len(encoded) > MAX_FRAME_BYTES:
        raise ConversationError(ConversationRefusal.INVALID_REQUEST)
    return encoded


class PeerCore:
    """The RPC half every worker peer shares: pending calls, replies, questions, events.

    A subclass provides ``alive``, ``execution_possible``, ``process_identity`` and
    ``_send(frame, encoded)``; it feeds each frame the worker emits to :meth:`_route`
    and calls :meth:`_ended` once, when the worker can emit no more.
    """

    def __init__(self, *, receive: Callable[[dict], None], lost: Callable[[], None]):
        self.receive, self.lost = receive, lost
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._pending: dict[str, Future] = {}
        self._closed = False

    def call(self, method: str, params: dict, *, timeout: float = 60) -> dict:
        rid = uuid.uuid4().hex
        future = Future()
        with self._lock:
            if not self.alive:
                raise ConversationError(ConversationRefusal.WORKER_LOST)
            self._pending[rid] = future
        try:
            self.write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            response = future.result(timeout=timeout)
            if "error" in response:
                code, data = response["error"].get("code"), response["error"].get("data")
                if code == 4130:
                    raise ConversationError(ConversationRefusal.RESPONSE_TOO_LARGE)
                message = response["error"].get("message")
                raise ConversationError(ConversationRefusal.NATIVE_REFUSAL,
                                        native_code=code if type(code) is int else None,
                                        native_data=data if isinstance(data, dict) else None,
                                        native_message=message if isinstance(message, str) else None)
            result = response.get("result")
            if not isinstance(result, dict):
                raise ConversationError(ConversationRefusal.NATIVE_REFUSAL)
            return result
        except TimeoutError as exc:
            # A missing reply is not evidence that the worker rejected the call.
            raise ConversationError(ConversationRefusal.UNKNOWN) from exc
        finally:
            with self._lock:
                self._pending.pop(rid, None)

    def write(self, frame: dict) -> None:
        encoded = encode_frame(frame)
        with self._write_lock:
            if not self.alive:
                raise ConversationError(ConversationRefusal.WORKER_LOST)
            self._send(frame, encoded)

    def _send(self, frame: dict, encoded: bytes) -> None:
        raise NotImplementedError

    def _route(self, frame: dict) -> None:
        with self._lock:
            rid = frame.get("id")
            pending = self._pending.get(rid) if isinstance(rid, str) and "method" not in frame else None
        if pending is not None:
            if not pending.done():
                pending.set_result(frame)
        elif "method" in frame:
            self.receive(frame)

    def _ended(self) -> None:
        with self._lock:
            self._closed = True
            pending = list(self._pending.values())
        for request in pending:
            if not request.done():
                request.set_exception(ConversationError(ConversationRefusal.WORKER_LOST))
        self.lost()
