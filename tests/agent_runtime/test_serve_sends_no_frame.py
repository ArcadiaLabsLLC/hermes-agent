"""The serve builds no snapshot frame and sends no whole-frame stream.

Row RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL: a
client that still sends the old stream subscribe gets the unknown-lane refusal, and nothing
shaped like a frame (hydrate / delta / patch / heartbeat) reaches it; booting the serve does
not import the frame builder or the stream.
"""

from __future__ import annotations

import sys

import agent_runtime
from tests.agent_runtime.test_serve_socket_lane import (  # noqa: F401 - the autouse fixture rides along
    _serve_boots_never_wait_on_the_disk,
    client,
    running_serve,
)

_FRAME_TYPES = {"hydrate", "delta", "patch", "heartbeat"}
_FRAME_MODULES = ("agent_runtime.snapshot", "agent_runtime.stream", "agent_runtime.serve_stream_hub")


def _is_frame_module(name: str) -> bool:
    return any(name == root or name.startswith(root + ".") for root in _FRAME_MODULES)


def test_an_old_stream_subscribe_is_refused_and_no_frame_reaches_the_client(monkeypatch):
    for name in [name for name in sys.modules if _is_frame_module(name)]:
        monkeypatch.delitem(sys.modules, name)
    for attr in ("snapshot", "stream", "serve_stream_hub"):
        monkeypatch.delattr(agent_runtime, attr, raising=False)
    with running_serve() as handle, client(handle) as (connection, hello):
        assert hello.get("event") == "hello_ok", hello
        assert handle.ready["ops"]["subscribe_lanes"] == []
        connection.send({"op": "subscribe", "lane": "stream"})
        connection.send({"op": "ping"})
        seen = []
        while (frame := connection.read_frame()) is not None:
            seen.append(frame)
            if frame.get("event") == "busy":
                break
        stdio = handle.sink.frames()
    refusals = [frame for frame in seen if frame.get("event") == "subscribe_denied"]
    assert refusals == [{"event": "subscribe_denied", "lane": "stream", "reason": "unsupported_lane"}]
    assert [frame for frame in seen + stdio if frame.get("type") in _FRAME_TYPES] == []
    assert sorted(name for name in sys.modules if _is_frame_module(name)) == []
