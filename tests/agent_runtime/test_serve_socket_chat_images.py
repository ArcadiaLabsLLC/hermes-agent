"""Large picture sends over the authenticated serve socket."""
import json
import socket
import threading
from types import SimpleNamespace

import pytest

from tests.agent_runtime.test_device_chat_link import MINE, _pair, _until, dialed  # noqa: F401 - fixture
from tests.agent_runtime.test_serve_gateway_lane import device_client, gateway_on, running_serve  # noqa: F401 - fixture


def test_a_full_size_picture_crosses_a_devices_chat_link_and_a_bigger_line_ends_it(gateway_on, dialed, monkeypatch):  # noqa: F811
    from agent_runtime.chat_turn import MAX_IMAGE_BYTES
    from agent_runtime.serve import MAX_LINE_BYTES
    from agent_runtime.serve.socket.serve_socket import chat_frames

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(chat_frames, "_LARGE_READS", slots)
    full = 4 * ((MAX_IMAGE_BYTES + 2) // 3)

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


def _png_bytes(size, index):
    """A valid one-pixel RGB PNG with a printable comment bringing it to the requested size."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    pixels = chunk(b"IDAT", zlib.compress(bytes([0, index, 0, 0]))) + chunk(b"IEND", b"")
    keyword = b"Comment\0"
    comment = keyword + b"x" * (size - len(header) - len(pixels) - 12 - len(keyword))
    return header + chunk(b"tEXt", comment) + pixels


def test_full_size_pictures_reach_the_turn_and_one_byte_over_gets_a_typed_refusal(
    isolate_agent_runtime_root, monkeypatch, tmp_path,
):
    import base64
    import hashlib
    import queue
    from pathlib import Path

    from agent_runtime.serve.socket.serve_socket import chat_frames
    from hermes_cli.harness_parts.chat_turn_argv import serve_harness
    from hermes_cli.harness_parts.parser import build_parser
    from tests.agent_runtime.test_serve_rpc_office import _read_rpc
    from tests.agent_runtime.test_serve_socket_lane import _read_until, client, running_serve
    from tests.hermes_cli.test_mission_chat_budget_payload import _SESSION_ID, _seed

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(chat_frames, "_LARGE_READS", slots)
    delivered = queue.Queue()

    class FixtureModel:
        def __init__(self, *args, **kwargs):
            pass

        def mission_chat_reply(self, persona, message, *args, user_image_paths=(), **kwargs):
            delivered.put([hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in user_image_paths])
            return SimpleNamespace(final_response="received pictures", input_tokens=1, output_tokens=2,
                                   total_tokens=3, latency_ms=1, profile_timing={}, raw={}, turn_outcome=None)

    home = tmp_path / "image-profile"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    (home / "config.yaml").write_text("agent:\n  image_input_mode: native\n", encoding="utf-8")
    from contextlib import closing
    from persistence.conversation.sessions import NewSession
    from tests._downstream.state_db_scope import open_test_store

    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.create(NewSession(session_id=_SESSION_ID, source="mission_chat"))
    _seed(monkeypatch, FixtureModel)

    def send(connection, rid, images):
        # JSON object order is immaterial. The method deliberately follows the large params.
        connection.send({"jsonrpc": "2.0", "id": rid,
                         "params": {"turn_request_id": rid, "persona_id": "dev", "session_id": _SESSION_ID,
                                    "persona_instance_id": "personainst_dev_agent_1", "message": "read", "images": images},
                         "method": "runtime.chat.message"})
        return _read_rpc(connection, rid)

    with running_serve(harness=serve_harness(build_parser), dispatch=None) as handle, client(handle) as (connection, hello):
        limit = hello["rpc"]["limits"]["images"]
        size = limit["max_image_bytes"]
        pictures = [_png_bytes(size, i) for i in range(limit["max_count"])]
        parts = [{"media_type": "image/png", "data_b64": base64.b64encode(pic).decode()} for pic in pictures]
        accepted = send(connection, "full-size", parts)
        assert accepted.get("result", {}).get("accepted"), accepted
        assert delivered.get(timeout=12) == [hashlib.sha256(pic).hexdigest() for pic in pictures]
        exit_frame = _read_until(connection, "exit")
        assert (exit_frame["id"], exit_frame["code"]) == (accepted["result"]["request_id"], 0)

        parts[0]["data_b64"] = base64.b64encode(_png_bytes(size + 1, 0)).decode()
        refused = send(connection, "one-over", parts)
        assert refused["error"]["data"]["reason"] == "image_too_large"
        assert slots.acquire(timeout=2), "the authenticated socket retained the slot after dispatch"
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
    from agent_runtime.serve import AuthenticatedRequestReader, caller_may_send_pictures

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


def test_ordinary_budget_credits_only_the_declared_attachment_data():
    from agent_runtime.serve import MAX_LINE_BYTES
    from agent_runtime.serve import _LineTooLong, parse_request_line

    # Two real field spellings together pay only for their own data. The text on
    # either side of that threshold remains ordinary request content.
    smaller = "a" * (MAX_LINE_BYTES // 3)
    near_limit_text = "m" * (MAX_LINE_BYTES - 512)
    params = {"images": [{"data_b64": smaller}], "files": [{"data": smaller}], "message": near_limit_text}
    request = {"jsonrpc": "2.0", "id": "fixture", "params": params, "method": "runtime.chat.message"}
    with socket.socket() as sock:
        sock.settimeout(1.0)
        assert parse_request_line(_read(request, sock)) == request
        params["message"] = "m" * MAX_LINE_BYTES
        with pytest.raises(_LineTooLong):
            _read(request, sock)
        request["method"] = "runtime.ping"
        params["message"] = near_limit_text
        with pytest.raises(_LineTooLong):
            _read(request, sock)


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
    read_loop(server, SimpleNamespace(closed=False), reader)
    assert reasons == (["client_disconnect"] if stop_during_read else ["read_error:ConnectionAbortedError"])
    assert slots.acquire(blocking=False)
    slots.release()
