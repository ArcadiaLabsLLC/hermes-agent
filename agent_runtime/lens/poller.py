"""The Lens poll door: a reader with a clock, under ``harness serve``.

Manual ``docs/agent-runtime-harness/lens.md#pacing`` (``poller.py``), stage L1. Started by the
serve that owns the home's socket (one writer over the store), stopped with the
serve's liveness event. It reads; it never schedules an agent (the exit door is
stage L2, and reads :func:`~agent_runtime.lens.episode.needs_admission`).

Each :meth:`LensPoller.tick` polls every due feed of every ENABLED monitor once:

* a read that answers records its number; a read that fails records a GAP — one
  gap row per failed poll, with the typed reason — and backs the feed off
  (interval x 2, x 4, capped at x 8) until it answers again;
* after each record, every rule on that feed is evaluated over its window and the
  rule's Episode moves (``episode.observe``);
* W1 source drift: after each pulled read, the feed's reserved ``source_broken:<feed_id>``
  Episode moves — opened while ``store_shapes.feed_broken`` holds, ``recovered`` on the next
  read with a value, ``closed_recovered`` when that read came from a later sealed revision;
* a feed the watcher could not see while the serve was down gets ONE
  ``watcher_offline`` gap at start (W8(a)): missed windows are gaps, never silence;
* a ``push`` feed is never read here (its ingress route writes it, L3): it is
  skipped by the tick, the offline catch-up and the deadline's confirming read;
* W3 host budget: a due read of an HTTP host first takes a token from that HOST's bucket
  (``host_budget.HostBudget``, shared by every monitor); a refused take DEFERS the read to
  the next tick, and a defer that outlasts the feed's continuity limit records ONE
  ``host_budget_deferred`` gap per elapsed limit, so a paused host is visible in the series;
  a ``429`` / ``503`` read's ``Retry-After`` pauses that HOST (``HostBudget.pause``), so every
  feed on it defers the same way until then;
* W3 conditional reads: an ``http_json`` feed's ``ETag`` / ``Last-Modified`` (and the read
  they answer) are held here, in memory, and sent back; a ``304`` answers that read's value
  with reason ``not_modified`` (not a gap: the server asserted it unchanged now). A restart
  holds no validators, so its first read is a full GET;
* a read is typed by ``sources.typed_result`` with the feed's recent raw reads (the
  outlier window, kept in memory: a restart refills it, and the guard abstains
  until it is full) and the monitor's newest dated exchange rate (W2(c), W5);
* ``missing_data`` is a clock form too: every tick it is judged with its gaps' reasons and
  the time the feed has been watched since (``WATCHER.since``, or the ingress listener's
  ``bound_since`` for a ``push`` feed) — never given a confirming read;
* W7 adaptive cadence: while a monitor's ``ends_within`` deadline is ahead, every
  feed of that monitor is read at most ``remaining / 4`` apart (never under
  :data:`ADAPTIVE_FLOOR_MS`, never slower than its own interval); and a deadline
  rule the CLOCK would fire is first given a confirming read of its feed this
  tick, so an extended deadline never opens an Episode on a stale read;
* after a pass, each monitor it wrote a reading (or a gap) for is announced once
  (``LensStore.announce_reading``: ``runtime.lens.changed`` kind ``reading``), so an open
  Lens panel re-reads without the frame.

The serve runs this on a daemon thread; the module keeps the watcher's state
(running / since / last tick) for the fold.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC
from typing import Any, Callable

from .episode import EPISODE_WRITE_ATTEMPTS, Episode, EpisodeState, observe
from .feed import is_push_feed
from .host_budget import HostBudget, host_key, is_private_reader, shared_budget
from .missed_deadlines import continues_missed, record_missed_deadlines, recorded_deadline
from .rules import CLOCK_FORMS, DEADLINE_FORMS, RuleForm, Verdict, continuity_limit, evaluate, rule_feed_ids, source_broken_rule_id
from .sources import read_feed_source
from .sources.transport import ReadReason, ReadResult, Validators
from .store import LensStore
from .store_schema import kept_open
from .store_values import MonitorState, from_ms, to_ms
from .store_shapes import drift_verdict, record_shape, repaired_since
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

logger = logging.getLogger(__name__)

TICK_SECONDS = 1.0
REST_SECONDS = 30.0
MAXIMUM_BACKOFF = 8
RETENTION_EVERY = timedelta(minutes=10)
#: A feed whose newest row is older than this many intervals was not watched.
_OFFLINE_INTERVALS = 1.5
#: W7: near a deadline a feed is read at most ``remaining / ADAPTIVE_DIVISOR`` apart,
#: and never faster than the floor (the politeness bound a source is owed, W3).
ADAPTIVE_DIVISOR = 4
ADAPTIVE_FLOOR_MS = 5000

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class _FeedClock:
    #: The source block everything below was learned from (:meth:`LensPoller._clock`).
    source: dict[str, Any]
    last_read: datetime | None = None
    failures: int = 0
    #: When a due read was first deferred by its host's budget (None while not deferred).
    deferred_since: datetime | None = None
    #: Conditional-read validators and the read they answer (W3, in memory only).
    validators: Validators = field(default_factory=Validators)
    #: The feed's recent raw reads, refused ones included (the outlier window).
    recent: deque = field(default_factory=lambda: deque(maxlen=64))

    def period(self, feed: dict[str, Any], deadline: datetime | None) -> timedelta:
        """The wait after the last read: backoff while failing, else the adaptive cadence
        (a quarter of the time the last read had left before ``deadline``)."""

        interval = timedelta(milliseconds=feed["interval_ms"])
        if self.failures:
            return interval * min(2 ** (self.failures - 1), MAXIMUM_BACKOFF)
        deadline_in = None if deadline is None or self.last_read is None else deadline - self.last_read
        if deadline_in is None or deadline_in <= timedelta(0):
            return interval
        floor = timedelta(milliseconds=ADAPTIVE_FLOOR_MS)
        return min(interval, max(floor, deadline_in / ADAPTIVE_DIVISOR))


@dataclass
class WatcherState:
    running: bool = False
    since: datetime | None = None
    last_tick: datetime | None = None

    def to_json(self) -> dict[str, Any]:
        def _at(moment: datetime | None) -> int | None:
            return None if moment is None else to_ms(moment)

        return {"running": self.running, "since_ms": _at(self.since), "last_tick_ms": _at(self.last_tick)}


WATCHER = WatcherState()


def _no_push_door() -> datetime | None:
    return None


@dataclass
class LensPoller:
    store_factory: Callable[[], LensStore] = LensStore
    clock: Clock = _utc_now
    client: Any = None
    host_budget: HostBudget | None = None
    #: Since when the serve's push door has been bound without a break (``ingress.listener_bound_since``,
    #: handed in by the serve and by the door itself); a poller handed none has no door to attest a push feed.
    push_bound_since: Callable[[], datetime | None] = _no_push_door
    _clocks: dict[tuple[str, str], _FeedClock] = field(default_factory=dict)
    _last_retention: datetime | None = None
    rests: bool = False  # the last pass found no monitor to watch

    # --- one pass -------------------------------------------------------------

    def catch_up(self) -> int:
        """Record one ``watcher_offline`` gap per enabled feed that went unwatched."""

        store, now, recorded = self.store_factory(), self.clock(), 0
        wrote: dict[str, None] = {}
        for monitor_id, manifest in self._enabled(store):
            for feed in manifest["feeds"]:
                if is_push_feed(feed):
                    continue
                latest = store.latest(monitor_id, feed["id"])
                horizon = timedelta(milliseconds=feed["interval_ms"] * _OFFLINE_INTERVALS)
                if latest is not None and now - from_ms(latest["observed_ms"]) > horizon:
                    # W8: a recorded deadline that passed in the outage is a ``missed`` Episode.
                    record_missed_deadlines(store, monitor_id, manifest, feed,
                                            offline_from=from_ms(latest["observed_ms"]), now=now)
                    store.record(monitor_id, feed["id"], observed_at=now, received_at=now, value=None,
                                 reason=ReadReason.WATCHER_OFFLINE.value)
                    wrote[monitor_id] = None
                    recorded += 1
        _announce_readings(store, wrote)
        return recorded

    def tick(self) -> int:
        """Poll every due feed once. Returns how many reads were made (confirming reads included)."""

        store, now, reads = self.store_factory(), self.clock(), 0
        wrote: dict[str, None] = {}  # the monitors this pass wrote a reading for, in order
        enabled = self._enabled(store)
        self.rests = not enabled
        for monitor_id, manifest in enabled:
            deadline = self._deadline(store, monitor_id, manifest, now)
            # A rate feed is read before the feeds it converts, so one tick's total uses one tick's rate.
            for feed in sorted(manifest["feeds"], key=lambda f: not _is_rate_feed(manifest, f["id"])):
                if is_push_feed(feed):
                    continue
                clock = self._clock(monitor_id, feed)
                if clock.last_read is not None and now < clock.last_read + clock.period(feed, deadline):
                    continue
                if self._admitted(store, monitor_id, feed, clock, now, wrote):
                    self._read(store, monitor_id, manifest, feed, now)
                    wrote[monitor_id] = None
                    reads += 1
        reads += self._clock_rules(store, now, wrote)
        _announce_readings(store, wrote)
        self._retention(store, now)
        WATCHER.last_tick = now
        return reads

    def _clock(self, monitor_id: str, feed: dict[str, Any]) -> _FeedClock:
        """The feed's clock, a new one when a sealed revision gave the feed another source: the old
        source's validators, recent values and backoff say nothing about the new one, and a ``304``
        against its validators would record the old source's value as the new one's."""

        clock = self._clocks.get((monitor_id, feed["id"]))
        if clock is None or clock.source != feed["source"]:
            clock = self._clocks[(monitor_id, feed["id"])] = _FeedClock(source=feed["source"])
        return clock

    def _admitted(self, store: LensStore, monitor_id: str, feed: dict[str, Any], clock: _FeedClock,
                  now: datetime, wrote: dict[str, None]) -> bool:
        """True when the feed's host budget admits a read now (W3). A refusal defers it, never
        drops it; a defer past the continuity limit records one ``host_budget_deferred`` gap."""

        key = host_key(feed)
        if key is None or self._budget().begin(key, now, private=is_private_reader(feed)) == 0:
            clock.deferred_since = None
            return True
        if clock.deferred_since is None:
            clock.deferred_since = now
        elif now - clock.deferred_since >= continuity_limit(timedelta(milliseconds=feed["interval_ms"])):
            store.record(monitor_id, feed["id"], observed_at=now, received_at=now, value=None,
                         reason=ReadReason.HOST_BUDGET_DEFERRED.value)
            wrote[monitor_id] = None
            clock.deferred_since = now
        return False

    def _budget(self) -> HostBudget:
        return shared_budget() if self.host_budget is None else self.host_budget

    def _read(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], feed: dict[str, Any],
              now: datetime) -> None:
        clock, key, result = self._clock(monitor_id, feed), host_key(feed), None
        try:
            result = read_feed_source(feed, owner=store.owner_of(monitor_id), client=self.client,
                                      sealed=True, validators=clock.validators)
        finally:
            if key is not None:
                self._budget().finish(key, now, reads=1 if result is None else result.host_reads,
                                      retry_after_ms=None if result is None else result.retry_after_ms)
        received = self.clock()
        self._record(store, monitor_id, manifest, feed, result, observed=now, received=received,
                     history=list(clock.recent))
        if result.value is not None:
            clock.recent.append(result.value)
        clock.failures = 0 if result.value is not None else clock.failures + 1
        clock.last_read = now

    def _deadline(self, store: LensStore, monitor_id: str, manifest: dict[str, Any],
                  now: datetime) -> datetime | None:
        """The monitor's nearest deadline still ahead, from its ``ends_within`` feeds (W7)."""

        nearest = None
        for rule in manifest["rules"]:
            if RuleForm(rule["form"]) not in DEADLINE_FORMS:
                continue
            latest = store.latest(monitor_id, rule["feed_id"])
            if latest is None or latest["value"] is None:
                continue
            deadline = from_ms(int(latest["value"]))
            if deadline > now and (nearest is None or deadline < nearest):
                nearest = deadline
        return nearest

    def _enabled(self, store: LensStore) -> list[tuple[str, dict[str, Any]]]:
        """The monitors this PC runs: ENABLED in its own store, which an admitted caller's
        ``runtime.lens.enable`` sets. A recipe that reaches the store any other way (a shared
        workspace's, a persona's proposal) is a DRAFT until then (RT-LENS-SHARED-RECIPES-OPT-IN)."""

        out = []
        for row in store.monitors(states=(MonitorState.ENABLED,)):
            if row["sealed"] is not None:
                out.append((row["monitor_id"], row["sealed"]["manifest"]))
        return out

    def _record(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], feed: dict[str, Any],
                result: ReadResult, *, observed: datetime, received: datetime,
                history: list[float] = ()) -> None:
        from .sources import typed_result

        received = max(observed, received)
        # W2 / W5: a read the feed's type, range or outlier guard refuses is a gap with its
        # reason; a money read with a total_cost is stored as its total.
        typed = typed_result(feed, result, history=history,
                             fx_rate=self._fx_rate(store, monitor_id, feed, observed))
        store.record(monitor_id, feed["id"], observed_at=observed, received_at=received,
                     value=typed.value, reason=typed.reason.value, http_status=typed.http_status)
        if not is_push_feed(feed):
            record_shape(store, monitor_id, feed["id"], shape=typed.shape, answered=typed.value is not None,
                         reason=typed.reason.value, at=received)
            self._source_drift(store, monitor_id, feed["id"], answered=typed.value is not None, at=received)
        for rule in manifest["rules"]:
            if feed["id"] in rule_feed_ids(rule):
                # Evaluated at the RECEIVE time: an observation is never later than its verdict.
                self._evaluate(store, monitor_id, manifest, rule, received)

    def _source_drift(self, store: LensStore, monitor_id: str, feed_id: str, *, answered: bool,
                      at: datetime) -> None:
        """W1: move the feed's reserved ``source_broken:<feed_id>`` Episode on this read."""

        rule_id = source_broken_rule_id(feed_id)
        verdict = drift_verdict(store, monitor_id, feed_id, answered=answered)

        def step(previous: Episode | None) -> Episode | None:
            repaired = (previous is not None and verdict is Verdict.HEALTHY
                        and repaired_since(store, monitor_id, feed_id, previous.first_seen))
            return observe(monitor_id=monitor_id, rule_id=rule_id,
                           next_ordinal=(previous.ordinal if previous else 0) + 1, verdict=verdict,
                           at=max(at, previous.last_seen) if previous else at, previous=previous,
                           close_recovered=repaired)

        _move_episode(store, monitor_id, rule_id, step)

    def record_pushed(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], feed: dict[str, Any], *,
                      value: float | None, reason: ReadReason, observed: datetime, received: datetime) -> None:
        """Record one push-door reading through the same typing, store and rule step as a poll (L3)."""

        self._record(store, monitor_id, manifest, feed, ReadResult(value=value, reason=reason),
                     observed=observed, received=received)

    def _fx_rate(self, store: LensStore, monitor_id: str, feed: dict[str, Any], at: datetime) -> float | None:
        """The newest exchange rate read no longer than ``fx.max_age_ms`` before ``at`` (W5)."""

        from .feed import fx_feed_id, value_type_of

        rate_feed = fx_feed_id(feed)
        if rate_feed is None:
            return None
        max_age = timedelta(milliseconds=value_type_of(feed)["total_cost"]["fx"]["max_age_ms"])
        rows = store.observations(monitor_id, rate_feed, start=at - max_age, end=at + timedelta(milliseconds=1))
        values = [row["value"] for row in rows if row["value"] is not None]
        return values[-1] if values else None

    def _clock_rules(self, store: LensStore, now: datetime, wrote: dict[str, None]) -> int:
        """W7: a deadline rule moves with the runtime clock, not only when its feed is read.

        A rule the clock would newly fire is first given a confirming read of its feed,
        unless that feed was read this tick. Returns the confirming reads made."""

        reads = 0
        for monitor_id, manifest in self._enabled(store):
            feeds = {feed["id"]: feed for feed in manifest["feeds"]}
            for rule in manifest["rules"]:
                if RuleForm(rule["form"]) not in CLOCK_FORMS:
                    continue
                feed = feeds[rule["feed_id"]]
                clock = self._clocks.get((monitor_id, rule["feed_id"]))
                pulled = not is_push_feed(feed) and RuleForm(rule["form"]) in DEADLINE_FORMS
                if pulled and (clock is None or clock.last_read != now) and self._would_open(
                        store, monitor_id, manifest, rule, now):
                    clock = self._clock(monitor_id, feed)
                    if not self._admitted(store, monitor_id, feed, clock, now, wrote):
                        # No confirming read the host allows: judge it next tick, never on a stale read.
                        continue
                    self._read(store, monitor_id, manifest, feed, now)
                    wrote[monitor_id] = None
                    reads += 1
                self._evaluate(store, monitor_id, manifest, rule, now)
        return reads

    def _would_open(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], rule: dict[str, Any],
                    now: datetime) -> bool:
        previous = store.latest_episode(monitor_id, rule["id"])
        if previous is not None and previous.state is EpisodeState.ACTIVE:
            return False
        if _continues_missed(store, monitor_id, rule, previous, now):
            return False  # the deadline a missed Episode names: no confirming read spent on it
        return self._verdict(store, monitor_id, manifest, rule, now, previous) is Verdict.FIRING

    def _evaluate(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], rule: dict[str, Any],
                  now: datetime) -> None:
        def step(previous: Episode | None) -> Episode | None:
            if _continues_missed(store, monitor_id, rule, previous, now):
                return previous  # one deadline, one admission: the missed Episode already is this read
            verdict = self._verdict(store, monitor_id, manifest, rule, now, previous)
            return observe(monitor_id=monitor_id, rule_id=rule["id"],
                           next_ordinal=(previous.ordinal if previous else 0) + 1,
                           verdict=verdict, at=now, previous=previous)

        _move_episode(store, monitor_id, rule["id"], step)

    def _verdict(self, store: LensStore, monitor_id: str, manifest: dict[str, Any], rule: dict[str, Any],
                 now: datetime, previous: Any):
        from .feed import Observation

        feeds = {feed["id"]: feed for feed in manifest["feeds"]}
        interval = max(timedelta(milliseconds=feeds[f]["interval_ms"]) for f in rule_feed_ids(rule))
        # A deadline's lead time is not an evidence window: it reads only the newest reads.
        lookback = 0 if RuleForm(rule["form"]) in DEADLINE_FORMS else rule["window_ms"]
        span = timedelta(milliseconds=lookback) + interval * (rule["samples"] + 3)
        observations = [
            Observation(monitor_id=monitor_id, feed_id=feed_id, sequence=row["sequence"],
                        observed_at=from_ms(row["observed_ms"]), received_at=from_ms(row["received_ms"]),
                        value=row["value"], gap=row["gap"], reason=row["reason"])
            for feed_id in rule_feed_ids(rule)
            for row in store.observations(monitor_id, feed_id, start=now - span, end=now + timedelta(milliseconds=1))
        ]
        pushed = is_push_feed(feeds[rule["feed_id"]])
        clock = self._clocks.get((monitor_id, rule["feed_id"]))
        if RuleForm(rule["form"]) is RuleForm.MISSING_DATA and clock is not None and not pushed:
            # A failing feed is backed off (x2...x8): a hole the watcher itself scheduled is watched.
            interval = max(interval, clock.period(feeds[rule["feed_id"]], None))
        # Watched without a break since (``missing_data``, §5 decision 3): the push door's bind for a
        # ``push`` feed, the watcher's start for a pulled one.
        return evaluate(rule, observations, now=now, expected_interval=interval,
                        was_firing=previous is not None and previous.state is EpisodeState.ACTIVE,
                        watched_since=self.push_bound_since() if pushed else WATCHER.since, pushed=pushed)

    def _retention(self, store: LensStore, now: datetime) -> None:
        from .retention import apply_retention

        if self._last_retention is None or now - self._last_retention >= RETENTION_EVERY:
            self._last_retention = now
            apply_retention(store, now)

    # --- the loop -------------------------------------------------------------

    def run(self, stop_event: threading.Event) -> None:
        WATCHER.running, WATCHER.since = True, self.clock()
        try:
            self.catch_up()
            written = lens_writes()
            while not stop_event.is_set():
                written.clear()
                try:
                    with kept_open():
                        self.tick()
                except Exception:
                    logger.warning("lens poll pass failed", exc_info=True)
                wait_for_work(stop_event, written, self.rests)
        finally:
            WATCHER.running = False


def lens_writes() -> threading.Event:
    """Set at each line of the event log: every write of the Lens store appends one, and so does the serve's end."""
    from agent_runtime.store import RING_LOG, wake_on

    written = threading.Event()
    wake_on(RING_LOG, written)
    return written


def wait_for_work(stop_event: threading.Event, written: threading.Event, rests: bool) -> None:
    """Each second while there is a monitor to watch; without one, until the store is written."""
    # MUTATION: wait for the stop alone and test_lens_without_a_monitor_sleeps_until_its_store_is_written takes 30 s.
    (written if rests else stop_event).wait(REST_SECONDS if rests else TICK_SECONDS)


def _announce_readings(store: LensStore, wrote: dict[str, None]) -> None:
    """One ``runtime.lens.changed`` kind ``reading`` per monitor a pass wrote readings for, after the pass:
    each names its monitor, so only the accounts that may read that monitor hear it."""

    # MUTATION: return here and test_a_poll_pass_that_writes_a_reading_pushes_one_reading_notice reddens.
    for monitor_id in wrote:
        store.announce_reading(monitor_id)


def _move_episode(store: LensStore, monitor_id: str, rule_id: str,
                  step: Callable[[Episode | None], Episode | None]) -> bool:
    """Move the rule's newest Episode by ``step`` with a compare-and-set (``LensStore.move_episode``):
    on a lost race re-read and step again, so a field another writer set is never written back stale."""

    for _ in range(EPISODE_WRITE_ATTEMPTS):
        previous = store.latest_episode(monitor_id, rule_id)
        nxt = step(previous)
        if nxt is None or nxt == previous or store.move_episode(previous, nxt):
            return True
    logger.warning("[LensEpisodeWriteContended] monitor=%s rule=%s", monitor_id, rule_id)
    return False


def _continues_missed(store: LensStore, monitor_id: str, rule: dict[str, Any], previous: Episode | None,
                      now: datetime) -> bool:
    """``missed_deadlines.continues_missed`` for an ``ends_within`` rule, read at ``now``."""

    if RuleForm(rule["form"]) is not RuleForm.ENDS_WITHIN:
        return False
    if previous is None or previous.state is not EpisodeState.MISSED:
        return False
    return continues_missed(previous, recorded_deadline(store, monitor_id, rule["feed_id"], to_ms(now)))


def _is_rate_feed(manifest: dict[str, Any], feed_id: str) -> bool:
    from .feed import fx_feed_id

    return any(fx_feed_id(feed) == feed_id for feed in manifest["feeds"])


def lens_shipped() -> bool:
    """True when this installation ships the ``eternia-lens`` plugin directory.

    The phone bundle does not list it (ruling 4: phones run no poller), so the
    phone's serve never starts a watcher — by packaging, not by a flag."""

    from hermes_cli.plugins import get_bundled_plugins_dir

    return (get_bundled_plugins_dir() / "eternia-lens" / "plugin.yaml").is_file()


def start_lens_poller(*, stop_event: threading.Event,
                      push_bound_since: Callable[[], datetime | None]) -> threading.Thread | None:
    """Start the watcher on a daemon thread; it stops with ``stop_event``. None when not shipped.
    ``push_bound_since`` is the push door's unbroken-bind time (``ingress.listener_bound_since``)."""

    if not lens_shipped():
        return None
    poller = LensPoller(push_bound_since=push_bound_since)
    return start_serve_thread(poller.run, args=(stop_event,), name="harness-serve-lens-poller")
