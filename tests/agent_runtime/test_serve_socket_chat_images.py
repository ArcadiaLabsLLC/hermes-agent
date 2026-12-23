"""Large picture sends over the authenticated serve socket."""
import contextlib
import json
import socket
import threading
from types import SimpleNamespace

import pytest

from tests.agent_runtime.test_device_chat_link import MINE, _pair, _until, dialed  # noqa: F401 - fixture
from tests.agent_runtime.test_serve_gateway_lane import device_client, gateway_on, running_serve  # noqa: F401 - fixture


def test_a_full_size_picture_crosses_a_devices_chat_link_and_a_bigger_line_ends_it(gateway_on, dialed, monkeypatch):  # noqa: F811
    from agent_runtime.serve import MAX_LINE_BYTES
    from agent_runtime.serve.socket.serve_socket import chat_frames

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(chat_frames, "_LARGE_READS", slots)
    full = 4 * ((5 * 1024 * 1024 + 2) // 3)

    def upload(connection, size):
        connection.send({"gw": {"jsonrpc": "2.0", "id": 1, "method": "image.attach_bytes", "params": {
            "profile": "ghost", "session_id": "x", "content_base64": "A" * size}}})
        return _until(connection, "gw")

    with running_serve() as serve, device_client(serve, _pair(MINE)) as (connection, _hello):
        for _picture in range(2):  # the link's own answer: the whole line came through, and its slot is free again
            assert upload(connection, full)["gw"]["error"]["data"]["reason"] == "profile_not_available"
        try:
            assert upload(connection, full + MAX_LINE_BYTES) is None
        except OSError:  # closed while it was still being sent
            pass
        assert slots.acquire(timeout=5)
        slots.release()


def test_absolute_attachment_deadline_survives_idle_reads_and_releases_capacity(monkeypatch):
    from agent_runtime.serve.socket.serve_socket import chat_frames
    from agent_runtime.serve import MAX_LINE_BYTES

    class Paused:
        def gettimeout(self):
            return 0.01

        def recv(self, _size):
            raise socket.timeout()

    # In-memory readers let a test advance the clock while a legitimate partial
    # picture is waiting for its next bytes. A smaller ordinary call still completes.
    now = [10.0]
    monkeypatch.setattr(chat_frames, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(chat_frames, "_LARGE_READ_SECONDS", 1.0)
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(chat_frames, "_LARGE_READS", slots)
    partial = b'{"params":{"images":[{"data_b64":"' + b"A" * MAX_LINE_BYTES
    reader = chat_frames.AuthenticatedRequestReader(Paused(), connection=None, may_send_pictures=lambda connection: True, initial=partial)
    try:
        with pytest.raises(socket.timeout):
            reader.read_line(deadline_seconds=None)
        assert not slots.acquire(blocking=False)
        small = chat_frames.AuthenticatedRequestReader(Paused(), connection=None, may_send_pictures=lambda connection: True, initial=b'{"op":"ping"}\n')
        assert small.read_line(deadline_seconds=None) == '{"op":"ping"}'
        now[0] += 2.0
        with pytest.raises(chat_frames.AttachmentReadTimeout):
            reader.read_line(deadline_seconds=None)
    finally:
        reader.release_frame()
    assert slots.acquire(blocking=False)
    slots.release()


def _read(data, sock, connection=None):
    from agent_runtime.serve import AuthenticatedRequestReader
    from agent_runtime.serve_methods import caller_may_send_pictures

    reader = AuthenticatedRequestReader(sock, connection=connection, may_send_pictures=caller_may_send_pictures,
                                        initial=json.dumps(data).encode() + b"\n")
    try:
        return reader.read_line(deadline_seconds=None)
    finally:
        reader.release_frame()


def test_an_upload_pays_for_its_own_data_and_nothing_beside_it():
    """A paired device's upload to its chat is credited one field, up to a picture's size."""
    from agent_runtime.serve import MAX_LINE_BYTES
    from agent_runtime.serve import _LineTooLong, parse_request_line

    def upload(method="file.attach", **params):
        return {"gw": {"method": method, "params": params}}

    data, near_limit_text = "a" * (3 * MAX_LINE_BYTES), "m" * (MAX_LINE_BYTES - 512)
    whole = upload(name=near_limit_text, data_url=data)
    with socket.socket() as sock:
        sock.settimeout(1.0)
        line = _read(whole, sock)
        assert parse_request_line(line) == whole
        assert parse_request_line(line) is parse_request_line(line)
        read_only_device = SimpleNamespace(authenticated=True, transport="gateway", device_id="fixture", device_tier="read")
        with pytest.raises(_LineTooLong):
            _read(whole, sock, connection=read_only_device)
        for frame in (upload(name="m" * MAX_LINE_BYTES, data_url=data), upload(data=data, data_url=data),
                      upload("prompt.submit", name="a.pdf", data_url=data), upload(data_url="a" * (9 * MAX_LINE_BYTES))):
            with pytest.raises(_LineTooLong):
                _read(frame, sock)


@pytest.mark.parametrize("stop_during_read", [False, True])
def test_a_disconnected_or_stopped_reader_returns_its_large_frame_slot(monkeypatch, stop_during_read):
    from agent_runtime.serve.socket.serve_socket import chat_frames
    from agent_runtime.serve import read_loop
    from agent_runtime.serve import MAX_LINE_BYTES

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(chat_frames, "_LARGE_READS", slots)
    stop = threading.Event()
    reasons = []
    server = SimpleNamespace(_stop=stop, _drop_connection=lambda _client, reason: reasons.append(reason))

    class Interrupted:
        def gettimeout(self):
            return 0.01

        def recv(self, _amount):
            if stop_during_read:
                stop.set()
                raise socket.timeout()
            raise ConnectionAbortedError()

    partial = b'{"params":{"images":[{"data_b64":"' + b"A" * MAX_LINE_BYTES
    reader = chat_frames.AuthenticatedRequestReader(Interrupted(), connection=None, may_send_pictures=lambda connection: True, initial=partial)
    read_loop(server, SimpleNamespace(closed=False, reading=contextlib.nullcontext), reader)
    assert reasons == (["client_disconnect"] if stop_during_read else ["read_error:ConnectionAbortedError"])
    assert slots.acquire(blocking=False)
    slots.release()
