"""One writer takes every chat's events to its readers, on the loop that owns their sockets.

Upstream's ``FanoutTransport`` starts a thread for each event that finds its reader idle, and with a model's fifty words
a second that is each word: the thread hands it to the loop, waits there for the answer and ends. What a reader gets
stays as it is: its own queue in order, bounded, written in one go as far as it has come; a slow reader holds up nobody
else's; what the end or a stop of a turn leaves queued is written. A reader without a socket on a loop keeps its thread.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import threading
import types
from collections.abc import Coroutine, Generator
from typing import Any

from agent_runtime.observability import somebody_records, work_summed

__layer__ = "lanes"
__all__ = ["one_writer_for_every_word"]

logger = logging.getLogger(__name__)
#: All of it in Insights: from a word queued to its bytes on each reader's socket.
STEP = "words sent to readers"


class _Writer:
    """One loop's. However many chats have something new, the loop is woken once for all of them."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop, self._lock = loop, threading.Lock()
        self._new: list[tuple[Any, Any]] = []
        self._at_work: set[asyncio.Task[None]] = set()

    def take(self, fanout: Any, peer: Any) -> None:
        """*peer* has something queued and nobody writes for it. Where the loop has ended, the reader is let go."""
        with self._lock:
            self._new.append((fanout, peer))
            # MUTATION: wake it each time and test_many_chats_wake_the_loop_once counts one for each.
            if len(self._new) > 1:
                return
        try:
            self._loop.call_soon_threadsafe(self._begin)
        except RuntimeError:
            with self._lock:
                left, self._new = self._new, []
            for each in left:
                _gone(*each)

    def _begin(self) -> None:
        with self._lock:
            new, self._new = self._new, []
        for fanout, peer in new:
            writing = _write_all(fanout, peer)
            task = self._loop.create_task(_measured(writing) if somebody_records() else writing)
            self._at_work.add(task)
            task.add_done_callback(self._at_work.discard)


@types.coroutine
def _parts(work: Coroutine[Any, Any, None]) -> Generator[Any, Any, None]:
    """*work*, with what it computes between its waits summed up: the loop computes other things while it waits."""
    go, given = work.send, None
    while True:
        try:
            with work_summed(STEP):
                awaited = go(given)
        except StopIteration:
            return
        try:
            go, given = work.send, (yield awaited)
        except BaseException as broke:  # the loop ends
            go, given = work.throw, broke


async def _measured(work: Coroutine[Any, Any, None]) -> None:
    await _parts(work)


def _gone(fanout: Any, peer: Any) -> None:
    with fanout._lock:
        peer.writing = False
        fanout._remove(peer)


async def _write_all(fanout: Any, peer: Any) -> None:
    """``FanoutTransport._drain`` as a task of the loop."""
    from tui_gateway.transport import FanoutBatch

    while True:
        with fanout._lock:
            if not peer.pending:
                peer.writing = False
                if not peer.attached:
                    fanout._remove(peer)
                return
            generation = peer.generation
            batch = FanoutBatch(list(peer.pending))
            peer.pending.clear()
            peer.pending_bytes = 0
        try:
            # MUTATION: write without the check and test_a_reader_that_left_gets_nothing_more gets the rest.
            written = await peer.transport.write_many_if_current_async(
                batch, functools.partial(fanout._is_current, peer, generation))
        except asyncio.CancelledError:  # the loop ends
            _gone(fanout, peer)
            raise
        except Exception:
            logger.debug("a reader's socket failed; it is let go", exc_info=True)
            written = False
        if not written:
            with fanout._lock:
                if peer.generation != generation:
                    continue
                peer.writing = False
                fanout._remove(peer)
            return


_making = threading.Lock()


def _writer_of(transport: Any) -> _Writer | None:
    """The writer of the loop its socket is on, kept there; None for a reader that has none."""
    loop = getattr(transport, "_loop", None)
    if loop is None or not hasattr(transport, "write_many_if_current_async"):
        return None
    if (writer := getattr(loop, "_hermes_one_writer", None)) is None:
        with _making:
            if (writer := getattr(loop, "_hermes_one_writer", None)) is None:
                writer = loop._hermes_one_writer = _Writer(loop)
    return writer


def one_writer_for_every_word(transport_module: Any) -> None:
    """Puts it in the place of ``FanoutTransport``'s threads; once a process."""
    fanout_class = transport_module.FanoutTransport
    queue = fanout_class.write
    if hasattr(queue, "__wrapped__"):
        return

    @functools.wraps(queue)
    def write(self: Any, obj: dict, **how: Any) -> bool:
        taken = []
        with self._lock:
            for peer in self._peers:
                if peer.attached and not peer.writing and (writer := _writer_of(peer.transport)) is not None:
                    peer.writing = True  # so ``queue`` starts no thread for it
                    taken.append((writer, peer))
        try:
            with work_summed(STEP):
                return queue(self, obj, **how)
        finally:
            for writer, peer in taken:
                writer.take(self, peer)

    fanout_class.write = write
