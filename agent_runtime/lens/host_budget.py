"""W3: one read budget per HOST, shared by every monitor that reads it.

Manual ``docs/agent-runtime-harness/lens.md#pacing``. A feed's own pacing
(``poller._FeedClock.period``) cannot see that four monitors read one host; this can.

* The host key is the lowercase hostname and effective port of the address a pulled HTTP
  source reads (``feed.feed_address``: ``http_json``'s and ``http_html``'s ``url``, ``prometheus``'s ``base_url``
  or its ``via: kube_proxy`` base). ``sql_readonly``, ``command_allowlisted`` and ``push`` read
  no host and spend no budget (:func:`host_key` answers None).
* Each host has a token bucket, in memory, process-wide (:func:`shared_budget`: the poller's reads
  and every preview spend from it): a public host refills at ``host_reads_per_minute_public`` (burst
  :data:`PUBLIC_BURST`), a host a feed reaches through ``allow_private_network`` — or the
  loopback ``kubectl proxy`` — at ``host_reads_per_minute_private`` (burst
  :data:`PRIVATE_BURST`): an operator's own Prometheus is not a third party.
* A ``429`` / ``503`` with ``Retry-After`` PAUSES the host (:meth:`HostBudget.pause`, §2
  decision 4): every take on it is refused until then, whatever its tokens — so every feed on
  the host defers, not only the one that was told.
* One read of a host at a time: :meth:`HostBudget.begin` admits a read and holds the host until
  :meth:`HostBudget.finish`, at most :data:`LONGEST_READ_MS`.
* A refused read is the poller's to DEFER, never to drop (``poller.LensPoller._admitted``); a preview
  answers how long to wait and does not wait itself.

No manifest key: a manifest describes a monitor, the budget describes a host shared by
monitors. The rates are root-config knobs (``lens/settings.py``).
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .feed import address_parts, feed_address

__layer__ = "policy"

PUBLIC_BURST = 5
PRIVATE_BURST = 20
#: A read is over by then: ``robots.txt`` and the page, each within ``transport.TOTAL_SECONDS``.
LONGEST_READ_MS = 40_000


def host_key(feed: dict[str, Any]) -> str | None:
    """``"<host>:<port>"`` for a pulled HTTP feed, else None (no host, no budget)."""

    address = feed_address(feed)
    if address is None:
        return None
    _scheme, host, port = address_parts(address)
    return f"{host}:{port}"


def is_private_reader(feed: dict[str, Any]) -> bool:
    """True when the feed reads its host as the operator's own (the private rate applies)."""

    return bool(feed.get("allow_private_network")) or "via" in feed["source"]


@dataclass
class _Bucket:
    tokens: float
    at: datetime


@dataclass
class HostBudget:
    """Token buckets keyed by host. ``take`` spends one read or answers False; ``begin`` … ``finish``
    is one read around it. The poller's thread and the previews' threads share one."""

    public_per_minute: int
    private_per_minute: int
    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _paused: dict[str, datetime] = field(default_factory=dict)
    #: The hosts being read now, each with the moment that read is over at the latest.
    _reading: dict[str, datetime] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def begin(self, key: str, now: datetime, *, private: bool) -> int:
        """0 when the read may start now, else how long to wait at most, in ms. Nothing is spent then."""

        with self._lock:
            over = self._reading.get(key)
            if over is not None and now < over:
                return _ms_until(over, now)
            if self.take(key, now, private=private):
                self._reading[key] = now + timedelta(milliseconds=LONGEST_READ_MS)
                return 0
            if key in self._paused:
                return _ms_until(self._paused[key], now)
            return max(1, math.ceil((1.0 - self._buckets[key].tokens) * 60_000 / self._per_minute(private)))

    def finish(self, key: str, now: datetime, *, reads: int, retry_after_ms: int | None) -> None:
        """The begun read is over: it made ``reads`` requests, and the host may have asked for a pause."""

        with self._lock:
            self._reading.pop(key, None)
            if retry_after_ms is not None:
                self.pause(key, now + timedelta(milliseconds=retry_after_ms))
            if reads > 1:
                self.charge(key, reads - 1)

    def _per_minute(self, private: bool) -> int:
        return self.private_per_minute if private else self.public_per_minute

    def pause(self, key: str, until: datetime) -> None:
        """Refuse every take on ``key`` before ``until`` (a later pause only extends it)."""

        if key not in self._paused or until > self._paused[key]:
            self._paused[key] = until

    def take(self, key: str, now: datetime, *, private: bool) -> bool:
        paused = self._paused.get(key)
        if paused is not None:
            if now < paused:
                return False
            del self._paused[key]
        rate = self._per_minute(private) / 60.0
        burst = float(PRIVATE_BURST if private else PUBLIC_BURST)
        bucket = self._buckets.setdefault(key, _Bucket(tokens=burst, at=now))
        elapsed = max(0.0, (now - bucket.at).total_seconds())
        bucket.tokens, bucket.at = min(burst, bucket.tokens + elapsed * rate), now
        if bucket.tokens < 1.0:
            return False
        bucket.tokens -= 1.0
        return True

    def charge(self, key: str, reads: int) -> None:
        """Spend ``reads`` more on a host whose read was admitted; what it owes delays the next take."""

        self._buckets[key].tokens -= reads


def _ms_until(moment: datetime, now: datetime) -> int:
    return max(1, math.ceil((moment - now) / timedelta(milliseconds=1)))


_shared: HostBudget | None = None
_shared_lock = threading.Lock()


def shared_budget() -> HostBudget:
    """The one budget of this process, at the root config's rates."""

    global _shared
    with _shared_lock:
        if _shared is None:
            from .settings import lens_setting

            _shared = HostBudget(public_per_minute=lens_setting("host_reads_per_minute_public"),
                                 private_per_minute=lens_setting("host_reads_per_minute_private"))
        return _shared
