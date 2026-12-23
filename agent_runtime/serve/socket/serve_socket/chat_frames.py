"""Authenticated chat attachment frames share the ordinary JSON envelope budget."""
from __future__ import annotations

import socket
import threading
import time

from agent_runtime.chats import MAX_FILE_COUNT, MAX_FILES_TOTAL_BYTES
from agent_runtime.serve.socket.serve_socket.vocabulary import MAX_LINE_BYTES
from agent_runtime.serve.socket.serve_socket.wire import ParsedRequestLine, _LineReader, _LineTooLong

__layer__ = "lanes"


def _b64_size(size: int) -> int:
    return 4 * ((size + 2) // 3)


_IMAGE_BYTES = _b64_size(5 * 1024 * 1024)  # a picture's 5 MiB, what upstream's data URLs carry at most
# Independent file parts have independent padding.
_FILE_BYTES = _b64_size(MAX_FILES_TOTAL_BYTES) + 4 * (MAX_FILE_COUNT - 1)
_MAX_CHAT_FRAME = MAX_LINE_BYTES + max(_IMAGE_BYTES, _FILE_BYTES)
_BASE64 = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="

# An active listener can serve dozens of clients. Only two large buffers (and their
# decoded representations) are in flight at once. Other senders wait under TCP backpressure.
_LARGE_READS = threading.BoundedSemaphore(2)
_LARGE_READ_SECONDS = 120.0


class AttachmentReadTimeout(Exception):
    pass


def _attachment_credit(message) -> int:
    """The one file a chat link's upload carries (``serve_process.gateway_relay``)."""

    if not isinstance(message, dict) or set(message) != {"gw"}:
        return 0
    frame = message["gw"]
    bound = {"file.attach": _IMAGE_BYTES, "image.attach_bytes": _IMAGE_BYTES, "media.attach_bytes": _FILE_BYTES}.get(
        frame.get("method") if isinstance(frame, dict) and isinstance(frame.get("method"), str) else None, 0)
    params = frame.get("params") if bound else None
    texts = [params.get(key) for key in ("content_base64", "data", "data_url")] if isinstance(params, dict) else []
    return min(bound, max((len(text) for text in texts if isinstance(text, str)), default=0))


class AuthenticatedRequestReader(_LineReader):
    """Read an enlarged line only after hello."""

    def __init__(self, sock, *, connection, may_send_pictures, initial=b""):
        super().__init__(sock, max_line_bytes=_MAX_CHAT_FRAME, initial=initial)
        self._connection = connection
        #: Whether this connection's caller may send a chat message (so pictures): the serve's method lane
        #: answers it and the admitter hands it in, so the socket reads no RPC tier itself.
        self._may_send_pictures = may_send_pictures
        self._expires = None
        self._has_slot = False

    def _check_size(self, size: int) -> None:
        super()._check_size(size)
        if size <= MAX_LINE_BYTES:
            return
        if self._expires is None:
            if not self._may_send_pictures(self._connection):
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
