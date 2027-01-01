"""The control pipe of a chat owner on Windows wakes for a client and for its stop, and its stop leaves nobody unread.

``_Windows`` plays the few calls of Windows the workers make, so that the order of things is tried on every computer.
The last two tests ask the real ones.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from agent_runtime.serve.lifecycle import owner_news, owner_pipe
from agent_runtime.store import rings_heard, wait_for_a_ring
from gateway import runtime_bootstrap_windows as native

ABORTED, WENT = 995, 232


class _Place:
    """One of the eight. A client can come to it while it is ``open``, waited at or not."""

    def __init__(self):
        self.open, self.words, self.accept = True, None, None


class _Accept:
    def __init__(self, windows):
        self.windows, self.event, self.error = windows, threading.Event(), None

    def end(self, error):
        with self.windows.one_at_a_time:
            if self.error is None:
                self.error = error
                self.event.set()

    def cancel(self):
        self.end(ABORTED)

    def GetOverlappedResult(self, _wait):
        assert self.error is not None, "it was left to the system before it had ended"
        return 0, self.error


class _Windows:
    WAIT_OBJECT_0 = NULL = 0
    GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING = 0x80000000, 0x40000000, 3

    def __init__(self):
        self.one_at_a_time = threading.RLock()
        self.places, self.accepts, self.woke, self.served, self.left_open = [], [], 0, [], []
        self.goes_to_wait = lambda _place: None

    def opens(self, *_args, **_how):
        self.places.append(made := _Place())
        return made

    def ConnectNamedPipe(self, place, overlapped):
        assert overlapped
        self.goes_to_wait(place)
        with self.one_at_a_time:
            self.accepts.append(made := _Accept(self))
            place.accept = made
            if place.open and place.words is None:
                return made
            if not place.open and place.words is None:
                place.open = True  # let go before, and waited at again
                return made
            made.end(0)  # somebody was there first
            return made

    def CreateFile(self, *_args, words=b""):
        with self.one_at_a_time:
            place = next((each for each in self.places if each.open), None)
            if place is None:
                raise OSError("all pipe instances are busy")
            place.open, place.words = False, words
            if place.accept is not None:
                place.accept.end(0)
            return object()

    def WaitForSingleObject(self, event, within):
        came = event.wait(within / 1000)
        self.woke += 1
        return 0 if came else 258

    def CloseHandle(self, handle):
        with self.one_at_a_time:
            if isinstance(handle, _Place):
                self.left_open += [handle] if handle.open else []
                handle.open = False

    def reads(self, place, *_args):
        if not place.words:
            raise BrokenPipeError("it went again")
        return place.words

    def lets_go(self, place):
        place.open, place.words, place.accept = False, None, None


@pytest.fixture
def quiet(monkeypatch):
    """Upstream's module with the eight workers asleep, for this test alone."""
    for owner, name in ((native.NativeControlServer, "close"), (native, "_accept")):
        monkeypatch.setattr(owner, name, getattr(owner, name))
    for _ in range(2):  # each profile's registration asks for it
        owner_pipe.wait_at_the_pipe_until_somebody_comes(native)
    return native


@pytest.fixture
def windows(quiet, monkeypatch):
    windows = _Windows()
    monkeypatch.setattr(native, "_native", lambda: windows)
    monkeypatch.setattr(native.NativeControlServer, "_create_pipe", windows.opens)
    monkeypatch.setattr(native, "_read_line", windows.reads)
    monkeypatch.setattr(native, "_peer_subject", lambda _handle, *, server: "sid:me")
    monkeypatch.setattr(native, "_write", lambda _handle, answer, _deadline: windows.served.append(answer))
    monkeypatch.setattr(native, "_disconnect_pipe", windows.lets_go)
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

    windows.CreateFile(words=b"hello")
    assert _until(lambda: windows.served == [b"hello sid:me"])
    assert _until(lambda: len(windows.accepts) == native._PIPE_INSTANCES + 1) and windows.woke == 1

    windows.CreateFile(words=b"late")
    began = time.monotonic()
    server.close()
    assert time.monotonic() - began < 2 and server._error is None
    assert windows.served == [b"hello sid:me", b"late sid:me"]  # who came before the stop has an answer
    # MUTATION: let upstream's own wait and stop run and all eight were open to a client when they went.
    assert windows.left_open == []
    server.close()  # as an owner does whose start failed halfway


def test_a_worker_that_was_just_going_to_wait_hears_of_the_stop(tmp_path, windows):
    server, goes, may = _opened(tmp_path, windows), threading.Event(), threading.Event()
    windows.goes_to_wait = lambda _place: (goes.set(), may.wait(5))
    windows.CreateFile(words=b"hello")
    assert goes.wait(5)
    stop = threading.Thread(target=server.close)
    stop.start()
    assert _until(lambda: sum(each.is_alive() for each in server._threads) == 1)
    may.set()
    stop.join(2)
    assert not stop.is_alive() and not any(each.is_alive() for each in server._threads) and windows.left_open == []


def test_the_serves_standing_question_lets_its_worker_go(tmp_path, windows):
    server, asked = _opened(tmp_path, windows), threading.Event()

    def waits(_raw, _subject):
        heard = rings_heard()
        asked.set()
        wait_for_a_ring(heard, 4)
        return b"rang"

    server.handler = waits
    windows.CreateFile(words=b"what rang?")
    assert asked.wait(5)
    began = time.monotonic()
    server.close()
    # MUTATION: ring nothing and the stop takes as long as the question.
    assert time.monotonic() - began < 2 and windows.served == [b"rang"] and windows.left_open == []


def test_a_client_that_came_and_went_leaves_the_worker_at_its_place(tmp_path, windows):
    server = _opened(tmp_path, windows)
    windows.accepts[0].end(WENT)
    assert _until(lambda: len(windows.accepts) == native._PIPE_INSTANCES + 1)
    assert all(thread.is_alive() for thread in server._threads)
    server.close()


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
def test_on_windows_a_client_of_a_stopping_owner_is_answered_or_finds_nobody(quiet, tmp_path):
    ends = []

    def asks(home):
        try:
            while True:
                assert native.query_runtime_control(home, b"hello", 5) == b"hello\n"
        except Exception as exc:
            ends.append(exc)

    for turn in range(40):
        (home := tmp_path / str(turn)).mkdir()
        server = native.NativeControlServer(home, lambda raw, _subject: raw + b"\n")
        server.start()
        clients = [threading.Thread(target=asks, args=(home,)) for _ in range(10)]
        for client in clients:
            client.start()
        time.sleep(0.03)
        server.close()
        for client in clients:
            client.join(10)
    assert len(ends) == 400 and {type(each) for each in ends} == {FileNotFoundError}, [e for e in ends if type(e) is not FileNotFoundError]
