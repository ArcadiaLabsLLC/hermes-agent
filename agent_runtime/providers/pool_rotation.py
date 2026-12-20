"""Typed downstream credential-selection state; credentials and priorities are never rotation cursors."""
from __future__ import annotations
import functools
import logging
import random
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from agent_runtime.providers.auth_extensions import read_pool_rotation_state, write_pool_rotation_state

__layer__ = "stores"

if TYPE_CHECKING:
    from agent.credential_pool import PooledCredential
logger = logging.getLogger(__name__)

#: Whether a pool selection made in this context writes the rotation cursor back.
#: ``False`` only inside :func:`pool_rotation_scope` — the readiness probe's
#: non-persisting resolution (MCF-16); every other selection persists, as upstream's does.
_persist_rotation = ContextVar("hermes_persist_provider_rotation", default=True)


@contextmanager
def pool_rotation_scope(persist):
    """Selections inside this block persist the rotation cursor iff ``persist``."""
    token = _persist_rotation.set(bool(persist))
    try:
        yield
    finally:
        _persist_rotation.reset(token)

@dataclass(frozen=True)
class PoolRotationCursor:
    """Where a provider's selection stands — as TYPED FIELDS, not as row order.

    MCF-44. The round-robin position used to have no field of its own: it WAS
    the order of the persisted credential rows, so "advance by one" meant
    renumbering every entry's ``priority`` and rewriting the whole credential
    store. That made a READ impossible without a write, moved ``auth.json``'s
    bytes on a quiescent store (MCF-16), and left ``priority`` meaning two
    different things at once.

    MCF-45. ``least_used``'s position is its USAGE VECTOR — the counts are
    exactly what decides its next pick, the same role ``last_selected_id`` plays
    for round-robin — and it had the opposite defect: it was incremented in
    memory and persisted NOWHERE, while ``load_pool`` rebuilds from disk on
    every call, so across processes the strategy always returned the same entry.
    One record holds both because they are one question ("where is selection?")
    asked by two strategies; a second record would be a second authority over
    the same answer.

    Persisted in its own sidecar beside ``auth.json``
    (:func:`agent_runtime.providers.auth_extensions.write_pool_rotation_state`). Selecting writes this
    record and NOTHING else — no credential row moves, and no token material is
    ever stored here: only ids the pool itself minted, and integers.
    """

    last_selected_id: Optional[str] = None
    #: ``credential id -> requests this pool has handed out``. Monotonic, and
    #: merged across processes by MAX rather than by last-writer-wins: two
    #: processes incrementing concurrently must never let the slower writer
    #: erase the faster one's usage, which would re-pin the strategy on the
    #: busiest key.
    request_counts: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_state(cls, state: Any) -> PoolRotationCursor:
        if not isinstance(state, dict):
            return cls()
        raw = state.get("last_selected_id")
        raw_counts = state.get("request_counts")
        counts: dict[str, int] = {}
        if isinstance(raw_counts, dict):
            for key, value in raw_counts.items():
                # A hand-edited or partially-written sidecar must degrade to
                # "no count for that id", never poison a min() with a string.
                if isinstance(key, str) and isinstance(value, int) and value > 0:
                    counts[key] = value
        return cls(
            last_selected_id=raw if isinstance(raw, str) and raw else None,
            request_counts=counts,
        )

    def to_state(self) -> dict[str, Any]:
        state: dict[str, Any] = {}
        if self.last_selected_id:
            state["last_selected_id"] = self.last_selected_id
        if self.request_counts:
            state["request_counts"] = dict(self.request_counts)
        return state

def read_pool_rotation_cursor(provider: str) -> PoolRotationCursor:
    """Load one provider's cursor. A missing/damaged sidecar starts at the top."""
    try:
        return PoolRotationCursor.from_state(read_pool_rotation_state(provider))
    except Exception:  # pragma: no cover - defensive; the reader never raises
        logger.debug(
            "credential pool: could not read rotation cursor for %s",
            provider, exc_info=True,
        )
        return PoolRotationCursor()

def write_pool_rotation_cursor(provider: str, cursor: PoolRotationCursor) -> Exception | None:
    """Persist one provider's cursor; the failure, if any, is returned rather than raised.

    A failure here does NOT fail the selection: the caller already holds a
    usable credential, and refusing to hand it over because the rotation
    bookkeeping did not land would turn housekeeping into an outage. The pool
    that picked names the degradation once (:meth:`PoolRotationMixin._persist_rotation_cursor`).
    """
    try:
        write_pool_rotation_state(provider, cursor.to_state())
    except Exception as exc:
        return exc
    return None

class PoolRotationMixin:
    #: Whether this pool already named a failed cursor write; set on the pool itself on its first failure.
    _rotation_persist_warned: bool = False

    def _persist_rotation_cursor(self) -> None:
        """Write the cursor; a failure is not silent either — this pool names the degradation (it
        stops distributing across processes) once, so every pool that hits it says so."""
        exc = write_pool_rotation_cursor(self.provider, self._rotation_cursor)
        if exc is not None and not self._rotation_persist_warned:
            self._rotation_persist_warned = True
            logger.warning(
                "credential pool: could not persist the %s rotation cursor "
                "(%s) — selection still succeeded, but rotation will not "
                "distribute across processes until this store is writable",
                self.provider, exc,
            )

    def _usage_counts(self) -> dict[str, int]:
        """The usage vector as it stands in memory, pruned to live entries.

        Built from ``self._entries`` rather than accumulated separately, so an
        entry removed from the pool takes its counter with it and the sidecar
        cannot grow without bound.
        """
        return {
            entry.id: entry.request_count
            for entry in self._entries
            if entry.request_count
        }

    def _sync_usage_counts_from_store(self) -> None:
        """Re-read the durable counts and merge them into memory by MAX (MCF-45).

        Re-read on every ``least_used`` selection, not once per pool, because
        the agent runtime holds ONE pool object per agent for the life of the
        process (``agent._credential_pool``). A pool loaded once and never
        refreshed would distribute perfectly within that process and be blind to
        every sibling — which is the defect this is fixing, one layer in. The
        cost is one read of a small JSON file per selection, against a selection
        that is about to make a network inference call.

        MAX rather than assignment in both directions: disk never lowers a live
        in-memory count (this process's own increments may not have landed yet),
        and memory never hides a higher count another process wrote.
        """
        durable = read_pool_rotation_cursor(self.provider)
        base = self._rotation_cursor if self._rotation_cursor is not None else durable
        for idx, entry in enumerate(self._entries):
            seen = durable.request_counts.get(entry.id, 0)
            if seen > entry.request_count:
                self._entries[idx] = replace(entry, request_count=seen)
        self._rotation_cursor = replace(base, request_counts=self._usage_counts())

    def _rotation_cursor_unlocked(self) -> PoolRotationCursor:
        if self._rotation_cursor is None:
            self._rotation_cursor = read_pool_rotation_cursor(self.provider)
        return self._rotation_cursor

    def _next_after_cursor(self, available: list[PooledCredential]) -> PooledCredential:
        """The available entry that FOLLOWS the cursor in priority order.

        Order comes from ``self._entries`` (operator priority); position comes
        from the typed cursor. Neither is derived from the other any more,
        which is the whole of MCF-44: rotating reorders nothing and rewrites
        nothing. Entries in cooldown are skipped without consuming a slot, and
        a cursor naming an id that has since left the pool restarts at the top
        rather than pinning the first entry forever.
        """
        order = [entry.id for entry in self._entries]
        by_id = {entry.id: entry for entry in available}
        last = self._rotation_cursor_unlocked().last_selected_id
        start = order.index(last) + 1 if last in order else 0
        for offset in range(len(order)):
            picked = by_id.get(order[(start + offset) % len(order)])
            if picked is not None:
                return picked
        return available[0]

    # Upstream's selection hooks (``agent/credential_pool_selection.py``: ``select``, ``_rotate_to``,
    # ``choose`` and ``commit`` call them). The fork's rule: round-robin advances a typed cursor in its
    # own sidecar instead of renumbering every row's priority, and ``least_used`` reads its usage vector
    # from that sidecar; a pick writes the cursor and nothing else (MCF-16 / MCF-44 / MCF-45).
    def _pick_least_used(self, available):
        self._sync_usage_counts_from_store()
        synced = {e.id: e for e in self._entries}
        return min((synced.get(e.id, e) for e in available), key=lambda e: e.request_count)

    def _strategy_pick(self, available):
        """The pool strategy's pick; a single candidate, or a strategy with no picker, takes the first."""
        pick = _strategy_pickers().get(self._strategy)
        if pick is None or len(available) < 2:
            return available[0]
        return pick(self, available)

    def _record_pick(self, entry, available, *, count=True, persist_rotation=None):
        if persist_rotation is None:
            persist_rotation = _persist_rotation.get()
        if count:
            entry = self._adopt(entry, persist=False, request_count=entry.request_count + 1)
            self._rotation_cursor = replace(self._rotation_cursor_unlocked(),
                last_selected_id=entry.id, request_counts=self._usage_counts())
            if persist_rotation:
                self._persist_rotation_cursor()
        self._current_id = entry.id
        return entry

    def _select_with_rotation(self, available, *, count=True, persist_rotation=None):
        """One pick and its record, as upstream's ``_select_unlocked`` makes them."""
        return self._record_pick(self._strategy_pick(available), available, count=count,
                                 persist_rotation=persist_rotation)


def _pick_random(pool, available):
    return random.choice(available)


@functools.cache
def _strategy_pickers() -> dict[str, Any]:
    """Upstream's strategy names (``agent.credential_pool``) -> this pool's picker.

    Built on first pick: ``agent.credential_pool`` imports this module while it loads.
    """
    from agent.credential_pool import STRATEGY_LEAST_USED, STRATEGY_RANDOM, STRATEGY_ROUND_ROBIN

    return {STRATEGY_RANDOM: _pick_random, STRATEGY_LEAST_USED: PoolRotationMixin._pick_least_used,
            STRATEGY_ROUND_ROBIN: PoolRotationMixin._next_after_cursor}

