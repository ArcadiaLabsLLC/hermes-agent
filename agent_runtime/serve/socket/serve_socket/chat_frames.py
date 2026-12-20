"""Authenticated chat attachment frames share the ordinary JSON envelope budget."""
from __future__ import annotations

import socket
import threading
import time

from agent_runtime.chat_turn import MAX_FILE_COUNT, MAX_FILES_TOTAL_BYTES
from agent_runtime.chat_turn import MAX_IMAGE_BYTES, MAX_IMAGES
from agent_runtime.serve.socket.serve_socket.vocabulary import MAX_LINE_BYTES
from agent_runtime.serve.socket.serve_socket.wire import ParsedRequestLine, _LineReader, _LineTooLong

__layer__ = "lanes"


def _b64_size(size: int) -> int:
    return 4 * ((size + 2) // 3)


_IMAGE_BYTES = _b64_size(MAX_IMAGE_BYTES)
# Independent file parts have independent padding.
_FILE_BYTES = _b64_size(MAX_FILES_TOTAL_BYTES) + 4 * (MAX_FILE_COUNT - 1)
_MAX_CHAT_FRAME = MAX_LINE_BYTES + MAX_IMAGES * _IMAGE_BYTES + _FILE_BYTES
_BASE64 = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="

# An active listener can serve dozens of clients. Only two large buffers (and their
# decoded representations) are in flight at once. Other senders wait under TCP backpressure.
_LARGE_READS = threading.BoundedSemaphore(2)
_LARGE_READ_SECONDS = 120.0


class AttachmentReadTimeout(Exception):
    pass


def _data_lengths(parts: list, count: int, field: str):
    for part in parts[:count]:
        if isinstance(part, dict) and isinstance(part.get(field), str):
            yield len(part[field])


def _caller_can_send_pictures(connection) -> bool:
    from agent_runtime.serve.authorization.callers import caller_for_connection
    from agent_runtime.serve.authorization.decision import authorize_call
    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD
    from agent_runtime.serve.rpc.serve_rpc.registry import method_tier

    return authorize_call(method_tier(CHAT_MESSAGE_METHOD), caller_for_connection(connection),
                          method=CHAT_MESSAGE_METHOD).ok


def _attachment_credit(message) -> int:
    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD

    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or message.get("op") is not None:
        return 0
    if message.get("method") != CHAT_MESSAGE_METHOD or not isinstance(params := message.get("params"), dict):
        return 0
    images = params.get("images")
    if not isinstance(images, list) or not images:
        return 0
    credit = sum(min(size, _IMAGE_BYTES) for size in _data_lengths(images, MAX_IMAGES, "data_b64"))
    files = params.get("files")
    if isinstance(files, list):
        credit += min(_FILE_BYTES, sum(_data_lengths(files, MAX_FILE_COUNT, "data")))
    return credit


class AuthenticatedRequestReader(_LineReader):
    """Read an enlarged line only after hello; the RPC still validates every attachment."""

    def __init__(self, sock, *, connection, initial=b""):
        super().__init__(sock, max_line_bytes=_MAX_CHAT_FRAME, initial=initial)
        self._connection = connection
        self._expires = None
        self._has_slot = False

    def _check_size(self, size: int) -> None:
        super()._check_size(size)
        if size <= MAX_LINE_BYTES:
            return
        if self._expires is None:
            if not _caller_can_send_pictures(self._connection):
                raise _LineTooLong()
            self._expires = time.monotonic() + _LARGE_READ_SECONDS
        remaining = self._expires - time.monotonic()
        if remaining <= 0:
            raise AttachmentReadTimeout()
        if not self._has_slot:
            # A waiting sender retains only the ordinary buffer plus one recv chunk.
            # Return to the server loop periodically so a stopped connection can unwind.
            self._has_slot = _LARGE_READS.acquire(timeout=min(remaining, self._sock.gettimeout() or remaining))
            if not self._has_slot:
                raise socket.timeout("waiting for an attachment read slot")
            if time.monotonic() >= self._expires:
                raise AttachmentReadTimeout()

    def _decode(self, data: bytearray) -> str:
        if len(data) <= MAX_LINE_BYTES:
            return super()._decode(data)
        # Bound JSON structure BEFORE constructing a Python object. Actual base64
        # contains none of these remaining bytes; a valid send spends them on its envelope.
        if len(data.translate(None, _BASE64)) > MAX_LINE_BYTES:
            raise _LineTooLong()
        try:
            line = ParsedRequestLine(data)
        except (ValueError, RecursionError):
            raise _LineTooLong() from None
        if len(data) - _attachment_credit(line.message) > MAX_LINE_BYTES:
            raise _LineTooLong()
        return line

    def release_frame(self) -> None:
        if self._has_slot:
            _LARGE_READS.release()
            self._has_slot = False
        self._expires = None
