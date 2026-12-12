"""The settled messaging lane and its connection-scoped status feed."""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from contextvars import copy_context
from dataclasses import dataclass, field
from typing import Any

from agent_runtime.messaging.platforms.models import Platform

__layer__ = "lanes"

logger = logging.getLogger(__name__)

LANE_CHANGED_METHOD = "runtime.messaging.lane.changed"
# One frame can be writing; only these many more may be queued behind it.
_PENDING_PER_CONNECTION = 8
LaneMark = tuple[str, str | None]
Sink = Callable[[dict[str, Any]], None]


def lane_wire(mark: LaneMark) -> dict[str, str | None]:
    return {"state": mark[0], "reason": mark[1]}


@dataclass
class _Subscriber:
    sink: Sink
    baseline: int = 0
    sending: bool = False
    active: bool = True
    writing: bool = False
    pending: deque[tuple[Platform, LaneMark]] = field(default_factory=deque)


class StatusFeed:
    """The baseline and the transitions after it, in commit order per connection.

    The reconciler records a mark without touching subscribers. After reconciliation, it
    fans out the queued marks to at most one writer per connection. A wedged writer cannot
    delay the reconciler or keep growing a queue, and leaves no second writer behind it.
    """

    def __init__(self, connected: Callable[[str, Sink], bool]) -> None:
        self._connected = connected
        self._lock = threading.Lock()
        self._states: dict[Platform, LaneMark] = {}
        self._revision = 0
        self._changes: deque[tuple[int, Platform, LaneMark]] = deque()
        self._subscribers: dict[str, _Subscriber] = {}

    def states(self) -> dict[Platform, LaneMark]:
        with self._lock:
            return self._states.copy()

    def record(self, platform: Platform, mark: LaneMark) -> bool:
        with self._lock:
            if self._states.get(platform) == mark:
                return False
            self._states[platform] = mark
            self._revision += 1
            if self._subscribers:
                self._changes.append((self._revision, platform, mark))
            return True

    def subscribe(self, key: str, sink: Sink) -> dict[Platform, LaneMark] | None:
        with self._lock:
            subscriber = self._subscribers.get(key)
            if subscriber is None:
                self._subscribers[key] = _Subscriber(sink, baseline=self._revision)
            elif subscriber.writing:
                # That write may have passed the transport's boundary already. Do not
                # issue a new baseline on the same connection while it is in flight.
                return None
            else:
                subscriber.sink = sink
                subscriber.baseline = self._revision
                subscriber.active = True
                subscriber.pending.clear()
            return self._states.copy()

    def unsubscribe(self, key: str) -> None:
        with self._lock:
            subscriber = self._subscribers.get(key)
            if subscriber is not None:
                self._retire(key, subscriber)

    def _retire(self, key: str, subscriber: _Subscriber) -> None:
        subscriber.active = False
        subscriber.pending.clear()
        # A sending subscriber keeps the writer slot until its last write has returned.
        if not subscriber.sending and self._subscribers.get(key) is subscriber:
            del self._subscribers[key]

    def flush(self) -> None:
        with self._lock:
            for key, subscriber in list(self._subscribers.items()):
                if not self._connected(key, subscriber.sink):
                    self._retire(key, subscriber)
            while self._changes:
                revision, platform, mark = self._changes.popleft()
                for key, subscriber in list(self._subscribers.items()):
                    if subscriber.active and revision > subscriber.baseline:
                        self._offer(key, subscriber, (platform, mark))

    def _offer(self, key: str, subscriber: _Subscriber, change: tuple[Platform, LaneMark]) -> None:
        if len(subscriber.pending) >= _PENDING_PER_CONNECTION:
            self._retire(key, subscriber)
            return
        subscriber.pending.append(change)
        if not subscriber.sending:
            subscriber.sending = True
            worker = threading.Thread(target=copy_context().run, args=(self._write, key, subscriber),
                                      name="messaging-status-push", daemon=True)
            try:
                worker.start()
            except RuntimeError:
                subscriber.sending = False
                self._retire(key, subscriber)
                logger.warning("messaging status writer could not start", exc_info=True)

    def _write(self, key: str, subscriber: _Subscriber) -> None:
        while True:
            with self._lock:
                if not subscriber.pending:
                    subscriber.sending = False
                    if not subscriber.active:
                        self._retire(key, subscriber)
                    return
                platform, mark = subscriber.pending.popleft()
                subscriber.writing = True
            frame = {"jsonrpc": "2.0", "method": LANE_CHANGED_METHOD,
                     "params": {"platform": platform.value, "lane": lane_wire(mark)}}
            delivered = _send_lane_frame(subscriber.sink, frame)
            with self._lock:
                subscriber.writing = False
                if not delivered:
                    subscriber.sending = False
                    self._retire(key, subscriber)
                    return


def _send_lane_frame(sink: Sink, frame: dict[str, Any]) -> bool:
    # The serve's reply sink counts failures that it swallows so an unrelated RPC can
    # clean up. Treat both that path and a raising emitter as a dead subscription.
    owner = getattr(sink, "__self__", None)
    failures = getattr(owner, "write_failures", 0)
    try:
        sink(frame)
    except Exception:  # health: allow BLE001 -- a failed transport must leave the feed
        return False
    return getattr(owner, "write_failures", 0) == failures
