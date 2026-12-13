"""Line framing and small wire coercions shared by the server and the client:
``_LineReader`` (bounded line reads), JSON object parsing, text
coercion, accept-error classification and the ``reached_at`` stamp.
"""

from __future__ import annotations

import errno
import json
import select
import socket
import time
from typing import Any

from agent_runtime.serve.socket.serve_socket.vocabulary import MAX_LINE_BYTES

__layer__ = "models"

__all__ = [
    "ParsedRequestLine",
    "parse_request_line",
    "_LineReader",
    "_LineTooLong",
    "_client_text",
    "_is_fatal_accept_error",
    "_parse_object",
    "_peer_text",
    "_reached_at",
]


# ── line framing ─────────────────────────────────────────────────────────────


class ParsedRequestLine(str):
    """A socket line with the JSON object already decoded during size admission."""

    message: Any

    def __new__(cls, data: bytearray):
        line = super().__new__(cls, data, "utf-8", "replace")
        line.message = json.loads(line)
        return line


def parse_request_line(line: str):
    return line.message if isinstance(line, ParsedRequestLine) else json.loads(line)


class _LineTooLong(Exception):
    pass


class _LineReader:
    """NDJSON line assembly over a byte stream, with a hard per-line bound."""

    def __init__(self, sock: Any, *, max_line_bytes: int = MAX_LINE_BYTES, initial: bytes = b"") -> None:
        self._sock = sock
        #: ``initial``: bytes a previous reader of this socket read past its last line.
        self._buffer = bytearray(initial)
        self._scanned = 0
        self._max = int(max_line_bytes)

    def read_line(self, *, deadline_seconds: float | None) -> str | None:
        """Next line, or None at end of stream.

        ``deadline_seconds`` bounds the WHOLE read (the hello phase); None means
        "wait as long as the socket's own timeout allows", and a socket timeout
        propagates so the caller can treat it as an idle lap.
        """

        deadline = None if deadline_seconds is None else time.monotonic() + deadline_seconds
        while True:
            end = self._buffer.find(b"\n", self._scanned)
            self._check_size(end if end >= 0 else len(self._buffer))
            if end >= 0:
                data = self._buffer
                self._buffer = data[end + 1:]
                del data[end:]
                self._scanned = 0
                return self._decode(data)
            self._scanned = len(self._buffer)
            if deadline is not None and time.monotonic() >= deadline:
                return None
            try:
                chunk = self._sock.recv(65536)
            except socket.timeout:  # noqa: UP041
                if deadline is None:
                    raise
                continue
            except BlockingIOError:
                # Windows: a TLS socket in timeout mode can answer a read that found nothing with
                # WSAEWOULDBLOCK (OpenSSL's SSL_ERROR_SYSCALL, which CPython raises as BlockingIOError)
                # instead of waiting, as a plain socket would. Nothing was consumed, so wait for the
                # socket the way its timeout says and read again (hermes row
                # RT-FU-FOUR-AGENT-RUNTIME-TESTS-RED-ON-MAIN-ON-WINDOWS: it closed a reverse lane with
                # ``read_error:BlockingIOError`` mid-conversation, about one run in three).
                # MUTATION: drop this arm and tests/agent_runtime/test_serve_socket_wire_reader.py's
                # test_a_read_that_would_block_waits_and_reads_again reddens on the BlockingIOError.
                try:
                    self._wait_readable()
                except socket.timeout:  # noqa: UP041
                    if deadline is None:
                        raise
                continue
            except ConnectionResetError:
                # A peer that closed rudely (RST) is a peer that is gone. The
                # distinction between FIN and RST is not one any caller of this
                # reader can act on differently, and raising it would turn an
                # ordinary disconnect into an error path.
                chunk = b""
            if not chunk:
                if self._buffer:
                    line = self._decode(self._buffer)
                    self._buffer.clear()
                    self._scanned = 0
                    return line
                return None
            self._buffer.extend(chunk)

    def _check_size(self, size: int) -> None:
        if size > self._max:
            raise _LineTooLong()

    def _decode(self, data: bytearray) -> str:
        return data.decode("utf-8", errors="replace")

    def _wait_readable(self) -> None:
        """Block until the socket has bytes, for as long as its own timeout allows (then ``socket.timeout``)."""

        pending = getattr(self._sock, "pending", None)
        if callable(pending) and pending():
            return
        timeout = self._sock.gettimeout()
        ready, _, _ = select.select([self._sock], [], [], timeout)
        if not ready:
            raise socket.timeout("timed out")  # noqa: UP041 - the caller's idle-lap signal

    def take_buffered(self) -> bytes:
        """Hand over the bytes read past the last line, when the socket changes hands."""

        buffered = bytes(self._buffer)
        self._buffer.clear()
        self._scanned = 0
        return buffered


def _parse_object(line: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _client_text(value: Any) -> str | None:
    """A client-supplied label, bounded and flattened.

    Client-controlled text lands in log lines and in ``harness status`` output,
    so it is capped and stripped of anything that could forge a second line.
    """

    if not isinstance(value, str):
        return None
    flattened = " ".join(value.split())
    return flattened[:64] or None


def _peer_text(peer: Any) -> str:
    try:
        return f"{peer[0]}:{peer[1]}"
    except Exception:
        return str(peer)


def _reached_at(sock: Any) -> dict[str, Any] | None:
    """``{host, port}`` the far side actually reached, or ``None``.

    D12. ``getsockname()`` on an ACCEPTED socket returns the local end of that
    particular connection — not the listener's bind — so on a wildcard listener
    it names the one interface this client arrived on. That is the measurement
    the pairing lane keeps re-deriving and throwing away.

    Never raises and never guesses: a socket that cannot answer, or answers
    with a sockaddr that is not an IP one (an AF_UNIX path, a raw family),
    yields ``None``. A wildcard or empty host is also refused — a bind address
    is not something anyone can dial (R-D1), and passing one along here would
    hand the far side exactly the ``0.0.0.0`` that lane spent a wave removing.
    """

    try:
        sockaddr = sock.getsockname()
    except Exception:
        return None
    try:
        host = str(sockaddr[0])
        port = int(sockaddr[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not host or host in {"0.0.0.0", "::", "*"} or port <= 0:
        return None
    return {"host": host, "port": port}


def _is_fatal_accept_error(exc: OSError) -> bool:
    return exc.errno in {errno.EBADF, errno.EINVAL, errno.ENOTSOCK}
