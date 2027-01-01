"""The control pipe of a chat owner on Windows wakes for a client and for its stop, and for nothing else.

``_Windows`` plays the few calls of Windows the workers make, so that the order of things is tried on every computer.
The last two tests ask the real ones.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from agent_runtime.serve.lifecycle import owner_news, owner_pipe
from agent_runtime.store import rings_heard
from gateway import runtime_bootstrap_windows as native

ABORTED, WENT = 995, 232


class _Event:
    def __init__(self):
        self.is_set = False


class _Accept:
    def __init__(self, windows):
        self.windows, self.event, self.error = windows, _Event(), None

    def end(self, error):
        with self.windows.moved:
            if self.error is None:
                self.error, self.event.is_set = error, True
                self.windows.moved.notify_all()

    def cancel(self):
        if self.windows.comes_late:
            self.windows.comes_late = False
            self.end(0)
        self.end(ABORTED)
        self.windows.cancelled += 1

    def GetOverlappedResult(self, _wait):
        assert self.error is not None, "it was left to the system before it had ended"
        return 0, self.error


class _Windows:
    WAIT_OBJECT_0 = 0

    def __init__(self):
        self.moved = threading.Condition()
        self.accepts, self.woke, self.cancelled, self.closed = [], 0, 0, []
        self.comes_late = False

    def ConnectNamedPipe(self, _handle, overlapped):
        assert overlapped
        self.accepts.append(made := _Accept(self))
        return made

    def WaitForMultipleObjects(self, events, every, within):
        assert not every
        with self.moved:
            self.moved.wait_for(lambda: any(each.is_set for each in events), min(within / 1000, 10))
        self.woke += 1
        return next((at for at, each in enumerate(events) if each.is_set), 258)

    def WaitForSingleObject(self, event, within):
        with self.moved:
            return 0 if self.moved.wait_for(lambda: event.is_set, within / 1000) else 258

    def CreateEventW(self, _security, by_hand, already, _name):
        assert by_hand and not already
        return _Event()

    def SetEvent(self, event):
        with self.moved:
            event.is_set = True
            self.moved.notify_all()

    def CloseHandle(self, handle):
        self.closed.append(handle)


@pytest.fixture
def quiet(monkeypatch):
    """Upstream's module with the eight workers asleep, for this test alone."""
    server = native.NativeControlServer
    for owner, name in ((server, "start"), (server, "_run"), (server, "close"), (native, "_accept")):
        monkeypatch.setattr(owner, name, getattr(owner, name))
    owner_pipe.wait_at_the_pipe_until_somebody_comes(native)
    return native


@pytest.fixture
def windows(quiet, monkeypatch):
    windows, served = _Windows(), []
    windows.served = served
    monkeypatch.setattr(native, "_native", lambda: windows)
    monkeypatch.setattr(native.NativeControlServer, "_create_pipe", lambda self, first=True: object())
    monkeypatch.setattr(native, "_read_line", lambda *_a: b"hello")
    monkeypatch.setattr(native, "_peer_subject", lambda _handle, *, server: "sid:me")
    monkeypatch.setattr(native, "_write", lambda _handle, answer, _deadline: served.append(answer))
    monkeypatch.setattr(native, "_disconnect_pipe", lambda _handle: None)
    return windows


def _until(true, seconds=5):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.005)
    return true()


def _opened(tmp_path, windows):
    server = native.NativeControlServer(tmp_path, lambda raw, subject: raw + b" " + subject.encode())
    server.start()
    assert _until(lambda: len(windows.accepts) == native._PIPE_INSTANCES)
    return server


def test_nobody_wakes_the_workers_but_a_client_and_the_stop(tmp_path, windows):
    server = _opened(tmp_path, windows)
    time.sleep(0.7)  # upstream's own would have looked again by now
    assert (len(windows.accepts), windows.woke) == (native._PIPE_INSTANCES, 0)

    windows.accepts[3].end(0)
    assert _until(lambda: windows.served == [b"hello sid:me"])
    assert _until(lambda: len(windows.accepts) == native._PIPE_INSTANCES + 1) and windows.woke == 1

    began, before = time.monotonic(), rings_heard()
    server.close()
    assert time.monotonic() - began < 2 and server._error is None
    assert windows.cancelled == native._PIPE_INSTANCES  # each accept that still waited, and it had ended
    assert sum(isinstance(handle, _Event) for handle in windows.closed) == 1  # the event, once nobody asks for it
    assert rings_heard() != before  # the serve's standing question lets its worker go
    server.close()  # as an owner does whose start failed halfway


def test_a_client_that_comes_while_the_owner_stops_is_served(tmp_path, windows):
    server = _opened(tmp_path, windows)
    windows.comes_late = True
    server.close()
    assert windows.served == [b"hello sid:me"] and server._error is None


def test_a_client_that_came_and_went_leaves_the_worker_at_its_place(tmp_path, windows):
    server = _opened(tmp_path, windows)
    windows.accepts[0].end(WENT)
    assert _until(lambda: len(windows.accepts) == native._PIPE_INSTANCES + 1)
    assert all(thread.is_alive() for thread in server._threads)
    server.close()


def test_a_server_upstream_made_before_looks_as_it_did(windows):
    assert native._accept(object(), 0.01) is False and windows.cancelled == 1


@pytest.mark.parametrize("answer, heard", [
    (b'{"ok": true, "result": {"life": "a"}}\n', ({"life": "a"}, True)), (b'{"ok": false}\n', (None, True)),
    (b"half", (None, True)), (FileNotFoundError(), (None, False)), (PermissionError(), (None, False)),
    (TimeoutError(), (None, True)), ("never", (None, True))])
def test_the_standing_question_on_the_pipe_hears_what_upstreams_asking_hears(monkeypatch, tmp_path, answer, heard):
    asked, over = [], threading.Event()

    def pipe(home, request, timeout):
        asked.append((home, json.loads(request)))
        if answer == "never":
            over.wait(5)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(native, "query_runtime_control", pipe)
    assert owner_news._ask_the_pipe(tmp_path, "what", params={"heard": {}}, timeout=0.3) == heard
    over.set()
    assert asked == [(tmp_path, {"verb": "what", "id": 1, "protocol": 1, "params": {"heard": {}}})]


@pytest.mark.platforms("windows")
def test_on_windows_the_pipe_rests_serves_and_stops_at_once(quiet, tmp_path, monkeypatch):
    real, accepts = native._native(), []

    class Counts:
        def __getattr__(self, name):
            return getattr(real, name)

        def ConnectNamedPipe(self, *args, **how):
            accepts.append(threading.current_thread().name)
            return real.ConnectNamedPipe(*args, **how)

    monkeypatch.setattr(native, "_native", Counts)
    server = native.NativeControlServer(tmp_path, lambda raw, subject: json.dumps([raw.decode(), subject]).encode() + b"\n")
    server.start()
    try:
        assert _until(lambda: len(accepts) == native._PIPE_INSTANCES)
        time.sleep(1.2)
        assert len(accepts) == native._PIPE_INSTANCES
        for _ in range(20):
            said, subject = json.loads(native.query_runtime_control(tmp_path, b"hello", 5))
            assert said == "hello" and subject.startswith("sid:S-1-")
        assert server._error is None, server._error
    finally:
        began = time.monotonic()
        server.close()
    assert time.monotonic() - began < 2 and not any(thread.is_alive() for thread in server._threads)


@pytest.mark.platforms("windows")
def test_on_windows_a_client_between_the_stop_and_the_cancel_is_served(quiet, tmp_path, monkeypatch):
    real, answers, came = native._native(), [], threading.Event()

    class AClientComes:
        def __getattr__(self, name):
            return getattr(real, name)

        def CreateFile(self, *args):
            handle = real.CreateFile(*args)
            came.set()
            return handle

        def WaitForMultipleObjects(self, *args):
            at = real.WaitForMultipleObjects(*args)
            if at != real.WAIT_OBJECT_0:
                client.start()
                assert came.wait(5)
            return at

    client = threading.Thread(target=lambda: answers.append(native.query_runtime_control(tmp_path, b"late", 5)))
    monkeypatch.setattr(native, "_PIPE_INSTANCES", 1)  # the client can come to no other
    monkeypatch.setattr(native, "_native", AClientComes)
    server = native.NativeControlServer(tmp_path, lambda raw, _subject: raw + b"\n")
    server.start()
    server.close()
    client.join(5)
    assert answers == [b"late\n"] and server._error is None
