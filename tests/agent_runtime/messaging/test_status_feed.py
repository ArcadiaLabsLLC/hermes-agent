"""A subscription reads one baseline, then bounded, ordered delivery of later lane facts."""

from __future__ import annotations

from collections import Counter
from queue import Queue
from threading import Event, current_thread

from agent_runtime.messaging.models import Platform
from agent_runtime.messaging.status_feed import StatusFeed
from hermes_cli.harness_parts.serve.frames import _SafeSink

TG = Platform.TELEGRAM
OFF = ("off", "disabled")
RUNNING = ("running", None)


def _notice(mark):
    return {"jsonrpc": "2.0", "method": "runtime.messaging.lane.changed",
            "params": {"platform": "telegram", "lane": {"state": mark[0], "reason": mark[1]}}}


def test_a_subscriber_starts_after_its_own_baseline():
    """Killing mutation: ignore each subscriber's baseline revision and replay an older queued transition."""
    early, late = Queue(), Queue()
    feed = StatusFeed(lambda _key, _emit: True)
    feed.record(TG, OFF)
    assert feed.subscribe("early", early.put) == {TG: OFF}
    feed.record(TG, RUNNING)
    assert feed.subscribe("late", late.put) == {TG: RUNNING}
    feed.flush()
    assert early.get(timeout=5) == _notice(RUNNING)

    feed.record(TG, OFF)
    feed.flush()
    assert late.get(timeout=5) == _notice(OFF)
    assert early.get(timeout=5) == _notice(OFF)

    feed.unsubscribe("early")
    feed.unsubscribe("early")
    feed.record(TG, RUNNING)
    feed.flush()
    assert late.get(timeout=5) == _notice(RUNNING)
    assert early.empty()


def test_slow_broken_and_departed_sinks_do_not_hold_up_a_healthy_connection():
    """A live writer is bounded, a swallowed failure is evicted and an idle disconnected sink is released."""
    entered, unblock, exited = Event(), Event(), Event()
    healthy = Queue()
    attempts = Counter()
    writer = []
    connected = {"healthy", "slow", "broken", "departed"}
    feed = StatusFeed(lambda key, _emit: key in connected)

    def blocked(_frame):
        attempts["slow"] += 1
        writer.append(current_thread())
        entered.set()
        unblock.wait(15)
        exited.set()

    class BrokenConnection:
        def emit(self, _frame):
            attempts["broken"] += 1
            raise ConnectionError("gone")

    def departed(_frame):
        attempts["departed"] += 1

    feed.subscribe("healthy", healthy.put)
    feed.subscribe("slow", blocked)
    broken = _SafeSink(BrokenConnection())
    feed.subscribe("broken", broken.emit)
    feed.subscribe("departed", departed)
    connected.remove("departed")
    try:
        # Broken/departed return to the caller as connection state, not as a lane transition.
        # Flush an unchanged feed before the first change to exercise the idle sweep.
        feed.flush()
        connected.add("departed")
        for index in range(20):
            mark = RUNNING if index % 2 == 0 else OFF
            feed.record(TG, mark)
            feed.flush()
            assert healthy.get(timeout=5) == _notice(mark)
            if index == 0:
                assert entered.wait(5)
        assert attempts == {"slow": 1, "broken": 1}
        assert feed.subscribe("slow", blocked) is None
    finally:
        unblock.set()
        assert exited.wait(5)
        writer[0].join(5)
        assert not writer[0].is_alive()
    assert attempts == {"slow": 1, "broken": 1}


def test_unsubscribe_cuts_off_a_busy_connection_without_waiting():
    entered, unblock = Event(), Event()
    attempts = Queue()
    writer = []
    feed = StatusFeed(lambda _key, _emit: True)

    def blocked(frame):
        writer.append(current_thread())
        attempts.put(frame)
        entered.set()
        unblock.wait(15)

    feed.subscribe("busy", blocked)
    try:
        feed.record(TG, RUNNING)
        feed.flush()
        assert entered.wait(5)
        feed.record(TG, OFF)
        feed.flush()
        feed.unsubscribe("busy")
        assert not unblock.is_set()
        assert feed.subscribe("busy", blocked) is None
        assert attempts.get(timeout=5) == _notice(RUNNING)
    finally:
        unblock.set()
        if writer:
            writer[0].join(5)
            assert not writer[0].is_alive()
    assert attempts.empty()
