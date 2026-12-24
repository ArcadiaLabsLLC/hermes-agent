"""Lens: one source cannot hold the watcher. A server that answers a byte at a time is given up on
after the whole read's limit, in the headers and in the body, and an unasked compression is not unpacked.

A loopback socket stands in for the server: the limit is a fact of a real connection.
Killing mutations: ``_expire`` does not call ``_shut`` (both drips); the ``deadline.expired`` answer after the
read is dropped (the body drip reads 9); the ``content-encoding`` refusal is dropped; ``_in_pieces`` is not
used (the small body unfolds to 32 MiB before it is cut).
"""

from __future__ import annotations

import socket
import threading
import time
import tracemalloc
import zlib

import pytest

from agent_runtime.lens.sources import read_feed_source, transport

HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"


@pytest.fixture
def serve():
    """``serve(first, drip)``: the address of a server that sends ``first``, then ``drip`` over and over."""

    listener = socket.create_server(("127.0.0.1", 0))
    done = threading.Event()
    threads = []

    def start(first: bytes, drip: bytes) -> str:
        def answer() -> None:
            connection, _ = listener.accept()
            with connection:
                connection.recv(65536)
                try:
                    connection.sendall(first)
                    while drip and not done.wait(0.02):
                        connection.sendall(drip)
                except OSError:
                    pass

        threads.append(threading.Thread(target=answer, daemon=True))
        threads[-1].start()
        return f"http://127.0.0.1:{listener.getsockname()[1]}/health"

    yield start
    done.set()
    listener.close()
    for thread in threads:
        thread.join(2)


@pytest.mark.timeout(5)
@pytest.mark.parametrize(("first", "drip", "answer"), [
    (HEAD, b"X-More: 1\r\n", (None, "timeout")),
    (HEAD + b"\r\n" + b'{"cpu": 9}', b" ", (None, "timeout")),
    (HEAD + b"Content-Encoding: zstd\r\nContent-Length: 10\r\n\r\n" + b'{"cpu": 9}', b"", (None, "source_failed")),
    (HEAD + b"Content-Length: 10\r\n\r\n" + b'{"cpu": 9}', b"", (9.0, "ok")),
], ids=["headers drip", "body drips", "unasked compression", "plain answer"])
def test_a_read_ends_at_its_limit(serve, monkeypatch, first, drip, answer):
    monkeypatch.setattr(transport, "TOTAL_SECONDS", 0.3)
    feed = {"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000, "allow_private_network": True,
            "source": {"url": serve(first, drip), "selector": "$.cpu"}}
    started = time.monotonic()
    result = read_feed_source(feed, owner=None, sealed=True)
    assert (result.value, result.reason.value) == answer
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("wbits", [31, 15], ids=["gzip", "deflate"])
def test_a_small_body_cannot_unfold_past_the_limit(serve, wbits):
    packer = zlib.compressobj(1, zlib.DEFLATED, wbits)
    body = b"".join(packer.compress(bytes(1 << 20)) for _ in range(32)) + packer.flush()
    name = b"gzip" if wbits == 31 else b"deflate"
    url = serve(HEAD + b"Content-Encoding: %s\r\nContent-Length: %d\r\n\r\n" % (name, len(body)) + body, b"")
    feed = {"version": 1, "id": "api", "kind": "http_json", "interval_ms": 5000, "allow_private_network": True,
            "source": {"url": url, "selector": "$.cpu"}}
    tracemalloc.start()
    try:
        result = read_feed_source(feed, owner=None, sealed=True)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result.reason.value == "too_large"
    assert peak < 8 << 20
