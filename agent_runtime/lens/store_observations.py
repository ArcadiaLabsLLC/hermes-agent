"""The observations and rollups tables: the readings a poll writes and the series read back.

:class:`ObservationRows` is mixed into ``LensStore`` and opens the file through its ``_db``. A recorded
gap is a row with ``value`` NULL and a typed ``reason``; ``series`` answers a bounded range with explicit
gaps (``runtime.lens.range``, ``lens_read``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .feed import Observation
from .store_values import MAXIMUM_RANGE_MS, MAXIMUM_RANGE_ROWS, SERIES_SCHEMA, from_ms, to_ms
from .wire_value import WireError, WireRefusal

__layer__ = "stores"

__all__ = ["ObservationRows"]


class ObservationRows:
    """The observations and rollups tables (mixed into ``LensStore``, uses its ``_db``)."""

    def record(self, monitor_id: str, feed_id: str, *, observed_at: datetime, received_at: datetime,
               value: float | None, reason: str, http_status: int | None = None) -> Observation:
        """Append one observation (``value`` None is a recorded gap). Sequence is per feed; ``revision``
        is the monitor's sealed revision as the row is written (W1 provenance; NULL when none is sealed)."""

        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            # The counter outlives retention, so a sequence is never reused after a fold.
            conn.execute("INSERT INTO feed_sequences VALUES (?, ?, 1) ON CONFLICT (monitor_id, feed_id) "
                         "DO UPDATE SET last = last + 1", (monitor_id, feed_id))
            sequence = int(conn.execute("SELECT last FROM feed_sequences WHERE monitor_id = ? AND feed_id = ?",
                                        (monitor_id, feed_id)).fetchone()[0])
            conn.execute("INSERT INTO observations (monitor_id, feed_id, sequence, observed_ms, received_ms, value, "
                         "reason, http_status, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, (SELECT revision FROM "
                         "monitors WHERE monitor_id = ? AND body IS NOT NULL))",
                         (monitor_id, feed_id, sequence, to_ms(observed_at), to_ms(received_at), value, reason,
                          http_status, monitor_id))
        return Observation(monitor_id=monitor_id, feed_id=feed_id, sequence=sequence, observed_at=observed_at,
                           received_at=received_at, value=value, gap=value is None)

    def observations(self, monitor_id: str, feed_id: str, *, start: datetime, end: datetime,
                     limit: int = 100_000) -> list[dict[str, Any]]:
        """Raw rows over ``[start, end)``, oldest first, each with its typed reason."""

        if not self.exists():
            return []
        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            rows = conn.execute(
                "SELECT sequence, observed_ms, received_ms, value, reason, http_status FROM observations "
                "WHERE monitor_id = ? AND feed_id = ? AND observed_ms >= ? AND observed_ms < ? "
                "ORDER BY observed_ms, sequence LIMIT ?",
                (monitor_id, feed_id, to_ms(start), to_ms(end), int(limit))).fetchall()
        return [
            {"monitor_id": monitor_id, "feed_id": feed_id, "sequence": seq, "observed_ms": obs, "received_ms": rec,
             "value": value, "gap": value is None, "reason": reason, "http_status": status}
            for seq, obs, rec, value, reason, status in rows
        ]

    def latest(self, monitor_id: str, feed_id: str) -> dict[str, Any] | None:
        if not self.exists():
            return None
        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            row = conn.execute(
                "SELECT sequence, observed_ms, value, reason, http_status FROM observations "
                "WHERE monitor_id = ? AND feed_id = ? ORDER BY sequence DESC LIMIT 1", (monitor_id, feed_id)).fetchone()
        if row is None:
            return None
        seq, obs, value, reason, status = row
        return {"monitor_id": monitor_id, "feed_id": feed_id, "sequence": seq, "observed_ms": obs, "value": value,
                "gap": value is None, "reason": reason, "http_status": status}

    def rollups(self, monitor_id: str, feed_id: str) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            rows = conn.execute("SELECT minute_ms, samples, gaps, minimum, maximum, total FROM rollups "
                                "WHERE monitor_id = ? AND feed_id = ? ORDER BY minute_ms",
                                (monitor_id, feed_id)).fetchall()
        return [{"minute_ms": m, "samples": s, "gaps": g, "min": lo, "max": hi, "sum": t}
                for m, s, g, lo, hi, t in rows]

    def latest_reads(self, monitor_id: str) -> dict[str, Any]:
        """The newest row of each feed of the monitor's SEALED manifest (``runtime.lens.latest``,
        ``lens_read``); a feed never read is None."""

        monitor = self.get(monitor_id)
        manifest = (monitor["sealed"] or {}).get("manifest") or {"feeds": []}
        return {"monitor_id": monitor_id, "latest": [self.latest(monitor_id, feed["id"]) for feed in manifest["feeds"]]}

    def series(self, monitor_id: str, feed_id: str, *, start_ms: int, end_ms: int,
               limit: int = MAXIMUM_RANGE_ROWS, rollup_limit: int | None = None) -> dict[str, Any]:
        """A bounded series over ``[start_ms, end_ms)`` with EXPLICIT gaps (``runtime.lens.range``,
        ``lens_read``): raw rows oldest first, at most ``limit`` (``truncated`` says so), and the
        feed-minute rollups in range — at most ``rollup_limit`` when one is given."""

        if not start_ms < end_ms or end_ms - start_ms > MAXIMUM_RANGE_MS:
            raise WireError(WireRefusal.INVALID_VALUE, "range_bound")
        self.get(monitor_id)
        rows = self.observations(monitor_id, feed_id, start=from_ms(start_ms), end=from_ms(end_ms), limit=limit + 1)
        rollups = [r for r in self.rollups(monitor_id, feed_id) if start_ms <= r["minute_ms"] < end_ms]
        out = {"series": SERIES_SCHEMA, "monitor_id": monitor_id, "feed_id": feed_id, "start_ms": start_ms,
               "end_ms": end_ms, "observations": rows[:limit], "truncated": len(rows) > limit, "rollups": rollups}
        if rollup_limit is not None:
            out["rollups"], out["rollups_truncated"] = rollups[-rollup_limit:], len(rollups) > rollup_limit
        return out
