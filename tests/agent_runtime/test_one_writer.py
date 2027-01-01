"""Every chat's words reach whoever reads along by one writer on the sockets' loop: all of them, in order, and no thread a word."""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.reply_stream import one_writer_for_every_word
from tests.waiting import wait_until
from tui_gateway import transport as upstream


class _Socket:
    """Like ``WSTransport``: written on its loop, each batch whole. *shut*: it takes nothing until told."""

    def __init__(self, loop, *, shut=False):
        self._loop, self.got, self.sends, self.closed = loop, [], 0, False
        self.open = asyncio.Event()
        shut or self.open.set()

    async def write_many_if_current_async(self, batch, is_current):
        self.sends += 1
        for line in batch.lines:
            await self.open.wait()
            if self.closed:
                return False
            if is_current is None or is_current():
                self.got.append(json.loads(line)["params"]["n"])
        return True

    def abort(self):
        self.closed = True


@pytest.fixture
def loop(monkeypatch):
    # A class of its own, so that no other test has the writer.
    monkeypatch.setattr(upstream, "FanoutTransport", type("FanoutTransport", (upstream.FanoutTransport,), {}))
    one_writer_for_every_word(upstream)
    one_writer_for_every_word(upstream)  # each profile's registration calls it
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


def _event(n):
    return {"jsonrpc": "2.0", "method": "event", "params": {"type": "message.delta", "n": n}}


def test_every_word_comes_in_order_and_none_starts_a_thread(loop, monkeypatch):
    begun = []
    monkeypatch.setattr(upstream.threading, "Thread", lambda **how: begun.append(how) or SimpleNamespace(start=lambda: None))
    page, phone = _Socket(loop), _Socket(loop)
    chats = [upstream.FanoutTransport(page, phone) for _ in range(10)]
    for n in range(300):
        assert chats[n % 10].write(_event(n))
    wait_until(lambda: len(page.got) == len(phone.got) == 300, timeout=10, what="every word")
    # MUTATION: leave the peers to upstream's queue and it starts a thread for each.
    assert not begun
    for reader in (page, phone):
        assert all([n for n in reader.got if n % 10 == chat] == list(range(chat, 300, 10)) for chat in range(10))


def test_a_slow_reader_holds_up_nobody_and_gets_all_at_the_end(loop):
    slow, quick = _Socket(loop, shut=True), _Socket(loop)
    chat = upstream.FanoutTransport(slow, quick)
    for n in range(50):
        chat.write(_event(n))
    wait_until(lambda: len(quick.got) == 50, timeout=10, what="the quick reader's words")
    assert not slow.got
    loop.call_soon_threadsafe(slow.open.set)  # the turn has ended meanwhile: nothing more is written
    wait_until(lambda: len(slow.got) == 50, timeout=10, what="the slow reader's words")
    assert slow.got == quick.got == list(range(50)) and slow.sends <= 2


def test_a_reader_that_left_gets_nothing_more(loop):
    reader = _Socket(loop, shut=True)
    chat = upstream.FanoutTransport(reader)
    chat.write(_event(0))
    wait_until(lambda: reader.sends == 1, timeout=10, what="the first word under way")
    chat.write(_event(1))
    chat.detach(reader)
    loop.call_soon_threadsafe(reader.open.set)
    wait_until(lambda: not chat._peers, timeout=10, what="the reader let go")
    assert reader.got == []
    assert chat.attach(reader) and chat.write(_event(2))  # it comes back
    wait_until(lambda: reader.got == [2], timeout=10, what="what came after")


def test_a_socket_that_fails_is_let_go_and_a_loop_that_ended_too(loop):
    broken, well = _Socket(loop), _Socket(loop)
    broken.closed = True
    chat = upstream.FanoutTransport(broken, well)
    chat.write(_event(0))
    wait_until(lambda: chat.transports() == [well], timeout=10, what="the broken one let go")
    ended = asyncio.new_event_loop()
    ended.close()
    gone = upstream.FanoutTransport(SimpleNamespace(_loop=ended, write_many_if_current_async=None, abort=lambda: None))
    gone.write(_event(0))
    assert not gone.has_transports() and not gone._peers


def test_many_chats_wake_the_loop_once(loop, monkeypatch):
    page, woken, wake = _Socket(loop), [], loop.call_soon_threadsafe
    held = threading.Event()
    loop.call_soon_threadsafe(held.wait, 5)  # the loop is busy while ten chats get a word
    monkeypatch.setattr(loop, "call_soon_threadsafe", lambda *a: woken.append(a) or wake(*a))
    for n in range(10):
        upstream.FanoutTransport(page).write(_event(n))
    held.set()
    wait_until(lambda: len(page.got) == 10, timeout=10, what="ten words")
    assert len(woken) == 1


def test_a_reader_without_a_socket_is_written_as_before(loop):
    got = []
    upstream.FanoutTransport(SimpleNamespace(write=lambda frame: got.append(frame["params"]["n"]) or True)).write(_event(7))
    wait_until(lambda: got == [7], timeout=10, what="the word")


def test_a_recording_says_what_the_words_took_and_their_order_stays(loop):
    from agent_runtime.observability.work_record import record_work

    record_work("start")
    try:
        slow, reader = _Socket(loop, shut=True), _Socket(loop)
        fanout = upstream.FanoutTransport(slow, reader)
        for n in range(50):
            fanout.write(_event(n))
        wait_until(lambda: len(reader.got) == 50)
        loop.call_soon_threadsafe(slow.open.set)
        wait_until(lambda: len(slow.got) == 50)
    finally:
        said = record_work("stop")
    # MUTATION: measure across its waits and the slow reader's wait is counted as computing.
    (line,) = [line for line in said["jobs"] if said["names"][line[0]] == "words sent to readers"]
    assert slow.got == reader.got == list(range(50)) and 0 < line[6] < 500_000
