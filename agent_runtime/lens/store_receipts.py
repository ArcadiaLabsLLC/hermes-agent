"""The receipts and receipt_rollups tables: one receipt per Episode the exit door admitted.

:class:`ReceiptRows` is mixed into ``LensStore`` and opens the file through its ``_db``. A receipt is
written once, with its Episode in the same transaction (``save_receipts``); a full table folds the expired
receipts first (``retention.fold_receipts``). The row shape and the transaction's writes are
``store_receipt_rows``.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, UTC
from typing import Any, Callable

from .episode import Episode
from .store_episode_rows import stale_pairs
from .store_receipt_rows import (RECEIPT_COLUMNS as _RECEIPT_COLUMNS, RECEIPT_READ as _RECEIPT_READ,
                                 insert_receipts, receipt_json as _receipt_json, receipt_row as _receipt_row,
                                 settle_receipts_full)
from .store_values import (CAPPED_OUTCOMES, IN_WORKSPACE, LensStoreError, MAXIMUM_RECEIPTS, ReceiptOutcome,
                           StoreRefusal, from_ms, to_ms)

__layer__ = "stores"

__all__ = ["ReceiptRows"]


class ReceiptRows:
    """The receipts and receipt_rollups tables (mixed into ``LensStore``, uses its ``_db`` and ``_changed``)."""

    def save_receipt(self, receipt: dict[str, Any], *, episode: Episode | None = None) -> bool:
        """Insert ``receipt`` (and ``episode``, in the SAME transaction). False when the
        Episode already has one: a receipt is written once, so a turn is forged once.

        At :data:`MAXIMUM_RECEIPTS` the expired receipts are folded first (``now`` is the
        receipt's own ``started_ms``, the door's clock); still full, False with ``episode``
        settled as ``turn_id`` ``receipts_full`` and no receipt row."""

        return self.save_receipts([(receipt, episode)])

    def save_receipts(self, pairs: list[tuple[dict[str, Any], Episode | None]], *,
                      also: Callable[[sqlite3.Connection], None] | None = None) -> bool:
        """:meth:`save_receipt` for several receipts at once — all of them or none, in ONE
        transaction with their Episodes and ``also(conn)`` (a digest closes its window there).
        A stored Episode no longer owed settles ``skipped_decided`` alone, and False: no turn."""

        self.principal.require_operator()  # Only the forge writes receipts and runs retention.
        rows, owed = [_receipt_row(receipt) for receipt, _ in pairs], True
        for folded in (False, True):
            inserted, moved = False, []
            with self._db() as conn:
                if any(conn.execute("SELECT 1 FROM receipts WHERE episode_id = ?", (row[0],)).fetchone() is not None
                       for row in rows):
                    return False
                if stale := stale_pairs(conn, pairs, ReceiptOutcome.SKIPPED_DECIDED.value):
                    pairs, rows, also, owed = stale, [_receipt_row(receipt) for receipt, _ in stale], None, False
                if conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] + len(rows) <= MAXIMUM_RECEIPTS:
                    moved, inserted = insert_receipts(conn, rows, pairs), True
                elif folded:
                    settle_receipts_full(conn, rows, pairs, turn_id=StoreRefusal.RECEIPTS_FULL.value)
                if (inserted or folded) and also is not None:
                    also(conn)
                if folded and not inserted:
                    return False
            if inserted:  # after the commit: a reader woken by the event sees the row
                for (receipt, episode), episode_moved in zip(pairs, moved):
                    self._receipt_changed(receipt)
                    if episode_moved:
                        self._episode_changed(episode)
                return owed
            from .retention import fold_receipts

            fold_receipts(self, from_ms(int(rows[0][_RECEIPT_COLUMNS.index("started_ms")])))
        return False

    def forging_receipts(self) -> list[dict[str, Any]]:
        """Every receipt whose turn's end is not written yet."""

        self.principal.require_operator()
        with self._db() as conn:
            rows = conn.execute(f"{_RECEIPT_READ} WHERE r.outcome = ?", (ReceiptOutcome.FORGING.value,)).fetchall()
        return [_receipt_json(row) for row in rows]

    def finish_receipt(self, episode_id: str, *, outcome: str, finished_ms: int, session_id: str | None = None,
                       artifact_handles: list[dict[str, Any]] = (), files: list[dict[str, Any]] = ()) -> dict[str, Any]:
        """Settle a ``forging`` receipt with what the turn left."""

        self.principal.require_operator()
        with self._db() as conn:
            updated = conn.execute(
                "UPDATE receipts SET outcome = ?, finished_ms = ?, session_id = ?, artifact_handles = ?, files = ? "
                "WHERE episode_id = ?",
                (str(outcome), int(finished_ms), session_id, json.dumps(list(artifact_handles), sort_keys=True),
                 json.dumps(list(files), sort_keys=True), episode_id)).rowcount
        if not updated:
            raise LensStoreError(StoreRefusal.RECEIPT_NOT_FOUND)
        settled = self.receipt(episode_id)
        self._receipt_changed(settled)
        return settled

    def _receipt_changed(self, receipt: dict[str, Any]) -> None:
        self._changed("lens.receipt.changed", monitor_id=receipt["monitor_id"], episode_id=receipt["episode_id"],
                      outcome=receipt["outcome"])

    def receipt(self, episode_id: str) -> dict[str, Any]:
        visible, owners = self.principal.predicate("r.monitor_id")
        with self._db() as conn:
            row = conn.execute(f"{_RECEIPT_READ} WHERE r.episode_id = ? AND {visible}",
                               (episode_id, *owners)).fetchone()
        if row is None:
            raise LensStoreError(StoreRefusal.RECEIPT_NOT_FOUND)
        return _receipt_json(row)

    def has_receipt(self, episode_id: str) -> bool:
        if not self.exists():
            return False
        visible, owners = self.principal.predicate("monitor_id")
        with self._db() as conn:
            return conn.execute(f"SELECT 1 FROM receipts WHERE episode_id = ? AND {visible}",
                                (episode_id, *owners)).fetchone() is not None

    def receipts(self, *, monitor_id: str | None = None, limit: int = 32,
                 workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Newest first; only ``workspace_id``'s monitors when it is given."""

        if not self.exists():
            return []
        visible, owners = self.principal.predicate("r.monitor_id")
        clauses, args = [visible], list(owners)
        if monitor_id is not None:
            clauses.append("r.monitor_id = ?")
            args.append(monitor_id)
        if workspace_id is not None:
            clauses.append("r." + IN_WORKSPACE)
            args.append(workspace_id)
        sql = _RECEIPT_READ + " WHERE " + " AND ".join(clauses)
        with self._db() as conn:
            rows = conn.execute(sql + " ORDER BY r.started_ms DESC, r.episode_id LIMIT ?",
                                [*args, int(limit)]).fetchall()
        return [_receipt_json(row) for row in rows]

    def receipt_rollups(self, monitor_id: str) -> list[dict[str, Any]]:
        """The folded days of ``monitor_id``, newest first: ``{day, outcome, count}`` (``day`` UTC ms)."""

        if not self.exists():
            return []
        visible, owners = self.principal.predicate("monitor_id")
        with self._db() as conn:
            rows = conn.execute(f"SELECT day_ms, outcome, count FROM receipt_rollups WHERE monitor_id = ? AND {visible} "
                                "ORDER BY day_ms DESC, outcome", (monitor_id, *owners)).fetchall()
        return [{"day": day, "outcome": outcome, "count": count} for day, outcome, count in rows]

    def receipts_today(self, monitor_id: str, now: datetime) -> int:
        """Receipts that spent this monitor's ``daily_turn_cap`` on ``now``'s UTC day."""

        if not self.exists():
            return 0
        day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = to_ms(day), to_ms(day + timedelta(days=1))
        with self._db() as conn:
            self.require_parent(conn, monitor_id)
            return int(conn.execute(
                f"SELECT COUNT(*) FROM receipts WHERE monitor_id = ? AND started_ms >= ? AND started_ms < ? "
                f"AND outcome IN ({', '.join('?' * len(CAPPED_OUTCOMES))})",
                (monitor_id, start, end, *CAPPED_OUTCOMES)).fetchone()[0])
