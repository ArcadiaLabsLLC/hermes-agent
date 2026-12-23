"""The monitors table: drafts, seals, states, recipe marks and proposals.

:class:`MonitorRows` is mixed into ``LensStore`` and opens the file through its ``_db``. It writes a
monitor's draft (``create``), freezes it as the next revision (``seal``), forgets a pending draft
(``drop_draft``), switches its state, and reads monitors back. The proposal limits and expiry
(``lens_propose``) and the shared-recipe marks (:func:`rekey_recipe_marks`) are written here and nowhere else.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, UTC
from typing import Any

from .manifest import read_manifest
from .seal import SealedManifest, seal_manifest
from .store_clock import clock_not_running, keep_clock, kept_clocks, settle_clock
from .store_values import (LensStoreError, MAXIMUM_MONITORS, MAXIMUM_PROPOSALS, MAXIMUM_PROPOSALS_PER_PERSONA,
                           MonitorState, PROPOSAL_TTL_MS, PROPOSALS_EXPIRED_RECEIPT, StoreRefusal, now_ms)
from .wire_value import canonical_bytes

__layer__ = "stores"

__all__ = ["MonitorRows", "rekey_recipe_marks"]


logger = logging.getLogger(__name__)


class MonitorRows:
    """The monitors table: drafts, seals, states, recipe marks, proposals (mixed into ``LensStore``, uses its ``_db``)."""

    def _row(self, conn: sqlite3.Connection, monitor_id: str) -> sqlite3.Row | None:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM monitors WHERE monitor_id = ?", (monitor_id,)).fetchone()

    def create(self, manifest: Any, *, proposal: bool = False, proposer: str | None = None,
               workspace_id: str | None = None, recipe_hash: str | None = None,
               repair_digest: str | None = None, evidence: dict | None = None) -> dict[str, Any]:
        """Write ``manifest`` as the monitor's DRAFT (new, or over an existing draft).

        ``proposal`` (``lens_propose``): a NEW monitor is also refused ``proposals_full`` while
        :data:`MAXIMUM_PROPOSALS` never-sealed drafts stand, or while ``proposer`` (the calling
        persona instance, when the turn names one) holds :data:`MAXIMUM_PROPOSALS_PER_PERSONA`,
        in the same transaction. Every create first retires the proposals older than
        :data:`PROPOSAL_TTL_MS`; the operator's write over a proposal adopts it (no expiry).
        A NEW monitor belongs to ``workspace_id`` (``store_scope``); a rewrite keeps its own.

        ``recipe_hash`` (``runtime.lens.recipe.add``): the draft is a shared recipe's, and carries
        the recipe's hash as ITS mark (``draft_recipe_hash``; the sealed revision's mark is not
        touched). A recipe only rewrites a monitor of its own workspace: the id held by
        another workspace's monitor is refused ``monitor_exists``, in the same transaction."""

        doc = read_manifest(manifest)
        with self._db() as conn:
            # A deferred SQLite transaction starts only at the first write. Reserve
            # the writer before inspecting the id, including across serve processes.
            conn.execute("BEGIN IMMEDIATE")
            row = self._row(conn, doc["monitor_id"])
            owner = self.principal.scope if row is None else row["client_scope"]
            if row is not None:
                self.principal.require_owner(owner)
            elif repair_digest is not None:
                raise LensStoreError(StoreRefusal.NOT_FOUND)
            _expire_proposals(conn, now_ms(), self.principal)
            if row is not None:
                row = self._row(conn, doc["monitor_id"])
                keep_clock(conn, row)
            if row is None:
                if owner is not None and _has_detached_data(conn, doc["monitor_id"]):
                    raise LensStoreError(StoreRefusal.NOT_FOUND)
                live = conn.execute("SELECT COUNT(*) FROM monitors WHERE state != ?", (MonitorState.RETIRED.value,))
                if live.fetchone()[0] >= MAXIMUM_MONITORS:
                    raise LensStoreError(StoreRefusal.CAPACITY)
                if proposal:
                    _proposal_room(conn, proposer)
                conn.execute("INSERT INTO monitors (monitor_id, state, draft, updated_ms, proposed, proposed_by, "
                             "workspace_id, draft_recipe_hash, client_scope) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (doc["monitor_id"], MonitorState.DRAFT.value, canonical_bytes(doc), now_ms(),
                              int(proposal), proposer if proposal else None, workspace_id, recipe_hash, owner))
            elif row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            elif recipe_hash is not None and row["workspace_id"] != workspace_id:
                raise LensStoreError(StoreRefusal.EXISTS)
            elif proposal:
                if repair_digest is None:
                    raise LensStoreError(StoreRefusal.EXISTS)
                if row["digest"] != repair_digest or row["draft"] is not None:
                    raise LensStoreError(StoreRefusal.DRAFT_PENDING)
                conn.execute("UPDATE monitors SET draft = ?, updated_ms = ? WHERE monitor_id = ?",
                             (canonical_bytes(doc), now_ms(), doc["monitor_id"]))
            else:  # the operator's write adopts a proposal: never expired, never a persona's share
                conn.execute("UPDATE monitors SET draft = ?, updated_ms = ?, proposed = 0, proposed_by = NULL, "
                             "draft_recipe_hash = COALESCE(?, draft_recipe_hash) WHERE monitor_id = ?",
                             (canonical_bytes(doc), now_ms(), recipe_hash, doc["monitor_id"]))
            if evidence:
                from .store_proposals import write_evidence, draft_digest

                write_evidence(conn, doc["monitor_id"], draft_digest(doc), evidence)
        self._changed("lens.monitor.changed", owner=owner, monitor_id=doc["monitor_id"], change="draft")
        return self.get(doc["monitor_id"])

    def seal(self, monitor_id: str) -> dict[str, Any]:
        """Freeze a draft without ever assigning or changing its owner."""
        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._required(conn, monitor_id)
            if row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            if row["draft"] is None:
                raise LensStoreError(StoreRefusal.NO_DRAFT)
            sealed = seal_manifest(json.loads(row["draft"]), revision=int(row["revision"]) + 1)
            keep_clock(conn, row)
            conn.execute("UPDATE monitors SET revision = ?, digest = ?, body = ?, draft = NULL, updated_ms = ?, "
                         "recipe_hash = COALESCE(draft_recipe_hash, recipe_hash), "
                         "draft_recipe_hash = NULL WHERE monitor_id = ?",
                         (sealed.revision, sealed.digest, sealed.body, now_ms(), monitor_id))
        self._changed("lens.monitor.changed", owner=row["client_scope"], monitor_id=monitor_id, change="sealed", revision=sealed.revision)
        return self.get(monitor_id)

    def preview_owner(self, monitor_id: str, *, new_only: bool = False) -> str | None:
        """An unsaved preview uses the caller. An edit uses the recorded owner."""
        if self.exists():
            with self._db() as conn:
                row = self._row(conn, monitor_id)
                if row is not None:
                    self.principal.require_owner(row["client_scope"])
                    if new_only:
                        raise LensStoreError(StoreRefusal.EXISTS)
                    return row["client_scope"]
        return self.principal.scope

    def require_publisher(self, monitor_id: str, digest: str) -> None:
        """A downloaded recipe or a local adoption is never proof of publication."""
        with self._db() as conn:
            self._required(conn, monitor_id)
            if not conn.execute("SELECT 1 FROM lens_publications WHERE monitor_id = ? AND digest = ?",
                                (monitor_id, digest)).fetchone():
                raise LensStoreError(StoreRefusal.NOT_FOUND)

    def mark_shared(self, monitor_id: str, recipe_hash: str, *, withdrawn: bool = False) -> None:
        """Record that this monitor's sealed revision IS the workspace's shared recipe of that hash
        (``runtime.lens.recipe.share``, the publisher's own monitor). Changes nothing else."""

        with self._db() as conn:
            self._required(conn, monitor_id)
            conn.execute("INSERT OR REPLACE INTO lens_publications VALUES (?, ?)", (monitor_id, recipe_hash))
            if not withdrawn:
                conn.execute("UPDATE monitors SET recipe_hash = ? WHERE monitor_id = ?", (recipe_hash, monitor_id))

    def drop_draft(self, monitor_id: str) -> dict[str, Any]:
        """Forget a SEALED monitor's pending next-revision draft; the sealed revision and its
        state stand (``runtime.lens.draft.drop``), and a recipe's draft takes its mark with it. A
        monitor never sealed has nothing to fall back to and is refused ``not_sealed`` — ``retire``
        discards that proposal."""

        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._required(conn, monitor_id)
            if row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            if row["draft"] is None:
                raise LensStoreError(StoreRefusal.NO_DRAFT)
            if row["body"] is None:
                raise LensStoreError(StoreRefusal.NOT_SEALED)
            conn.execute("UPDATE monitors SET draft = NULL, draft_recipe_hash = NULL, updated_ms = ? "
                         "WHERE monitor_id = ?", (now_ms(), monitor_id))
        self._changed("lens.monitor.changed", owner=row["client_scope"], monitor_id=monitor_id, change="draft_dropped")
        return self.get(monitor_id)

    def set_state(self, monitor_id: str, state: MonitorState) -> dict[str, Any]:
        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._required(conn, monitor_id)
            if row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            if state is not MonitorState.RETIRED and row["body"] is None:
                raise LensStoreError(StoreRefusal.NOT_SEALED)
            conn.execute("UPDATE monitors SET state = ?, updated_ms = ? WHERE monitor_id = ?",
                         (state.value, now_ms(), monitor_id))
        self._changed("lens.monitor.changed", owner=row["client_scope"], monitor_id=monitor_id, change="state", state=state.value)
        if state is MonitorState.RETIRED:  # stopped for good: its open Episodes can never move again
            from .store_scope import close_orphans

            close_orphans(self, datetime.now(UTC), monitor_ids=(monitor_id,))
        return self.get(monitor_id)

    def _required(self, conn: sqlite3.Connection, monitor_id: str) -> sqlite3.Row:
        row = self._row(conn, monitor_id)
        if row is None:
            raise LensStoreError(StoreRefusal.NOT_FOUND)
        self.principal.require_owner(row["client_scope"])
        return row

    def sealed(self, monitor_id: str) -> SealedManifest | None:
        with self._db() as conn:
            row = self._required(conn, monitor_id)
        if row["body"] is None:
            return None
        return SealedManifest(monitor_id=monitor_id, revision=int(row["revision"]), digest=row["digest"],
                              body=bytes(row["body"]))

    def get(self, monitor_id: str) -> dict[str, Any]:
        with self._db() as conn:
            row, clocks = self._required(conn, monitor_id), kept_clocks(conn, monitor_id)
        return self._summary(row, clocks)

    def dismiss_clock(self, monitor_id: str) -> dict[str, Any]:
        """The person set the clock this monitor once held as a schedule, or wants it no more
        (``runtime.lens.clock.dismiss``): it is not told again."""

        with self._db() as conn:
            row = self._required(conn, monitor_id)
            settle_clock(conn, monitor_id)
        self._changed("lens.monitor.changed", owner=row["client_scope"], monitor_id=monitor_id, change="clock_dismissed")
        return self.get(monitor_id)

    def _summary(self, row: sqlite3.Row, clocks: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
        sealed = None
        if row["body"] is not None:
            sealed = SealedManifest(monitor_id=row["monitor_id"], revision=int(row["revision"]),
                                    digest=row["digest"], body=bytes(row["body"]))
        return {
            "monitor_id": row["monitor_id"],
            "state": row["state"],
            "sealed": None if sealed is None else {**sealed.reference(), "manifest": sealed.manifest()},
            "draft": None if row["draft"] is None else json.loads(row["draft"]),
            "updated_at_ms": int(row["updated_ms"]),
            "workspace_id": row["workspace_id"],
            "recipe_hash": row["draft_recipe_hash"] or row["recipe_hash"],
            "recipe_draft": row["draft_recipe_hash"] is not None,
            "clock_not_running": clock_not_running(row, clocks),
        }

    def monitors(self, *, states: tuple[MonitorState, ...] | None = None) -> list[dict[str, Any]]:
        return [monitor for _, monitor in self.owned_monitors(states=states)]

    def owned_monitors(self, *, states: tuple[MonitorState, ...] | None = None
                       ) -> list[tuple[str | None, dict[str, Any]]]:
        """Read owners beside manifests in one snapshot. Never put a digest in a wire summary."""
        if not self.exists():
            return []
        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            visible, args = self.principal.predicate("monitor_id")
            rows = conn.execute(f"SELECT * FROM monitors WHERE {visible} ORDER BY monitor_id", args).fetchall()
            clocks = kept_clocks(conn)
        wanted = None if states is None else {s.value for s in states}
        return [(row["client_scope"], self._summary(row, clocks)) for row in rows
                if (wanted is None or row["state"] in wanted)
                and (self.principal.scope is not None or self.principal.admits(row["client_scope"]))]


#: A proposal still waiting for the operator: proposed, never sealed, not retired.
_OPEN_PROPOSALS = "FROM monitors WHERE proposed = 1 AND body IS NULL AND state = 'draft'"


def _has_detached_data(conn: sqlite3.Connection, monitor_id: str) -> bool:
    """An orphan cannot be claimed by reusing its id, even after retention."""
    tables = ("episodes", "receipts", "receipt_rollups", "lens_actions", "ingress_routes", "observations",
              "feed_sequences", "rollups", "episode_spend", "lens_publications", "feed_shapes", "proposal_evidence",
              "digest_windows", "clocks_not_running")
    present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "budget_limits" in present and conn.execute(
            "SELECT 1 FROM budget_limits WHERE scope = ?", ("monitor:" + monitor_id,)).fetchone():
        return True
    return any(conn.execute(f"SELECT 1 FROM {table} WHERE monitor_id = ? LIMIT 1", (monitor_id,)).fetchone()
               for table in tables if table in present)


def _proposal_room(conn: sqlite3.Connection, proposer: str | None) -> None:
    """Refuse ``proposals_full`` when the global share or the proposer's own share is taken."""

    drafts = conn.execute("SELECT COUNT(*) FROM monitors WHERE state = ? AND body IS NULL",
                          (MonitorState.DRAFT.value,)).fetchone()[0]
    if drafts >= MAXIMUM_PROPOSALS:
        raise LensStoreError(StoreRefusal.PROPOSALS_FULL)
    if proposer and conn.execute(f"SELECT COUNT(*) {_OPEN_PROPOSALS} AND proposed_by = ?",
                                 (proposer,)).fetchone()[0] >= MAXIMUM_PROPOSALS_PER_PERSONA:
        raise LensStoreError(StoreRefusal.PROPOSALS_FULL)


def _expire_proposals(conn: sqlite3.Connection, now_ms: int, principal) -> None:
    """Retire every open proposal untouched for :data:`PROPOSAL_TTL_MS`."""

    visible, args = principal.predicate("monitor_id")
    expired = [row[0] for row in conn.execute(
        f"SELECT monitor_id {_OPEN_PROPOSALS} AND updated_ms < ? AND {visible}",
        (now_ms - PROPOSAL_TTL_MS, *args))]
    if not expired:
        return
    conn.executemany("UPDATE monitors SET state = ?, updated_ms = ? WHERE monitor_id = ?",
                     [(MonitorState.RETIRED.value, now_ms, monitor_id) for monitor_id in expired])
    logger.info(PROPOSALS_EXPIRED_RECEIPT, len(expired), ",".join(expired[:16]))


def rekey_recipe_marks(conn: sqlite3.Connection, pairs: list[tuple[str, str]]) -> None:
    """Move each ``(new, old)`` recipe mark to the re-keyed shelf document's hash, inside the realm
    re-key's own transaction (``realm_rekey_outside._rekey_lens``). The re-key rewrites each shelf
    document's ``workspace_id``, so its hash moves; without this every added or shared recipe of a
    re-keyed workspace would read ``update_available`` over the very version it runs."""

    if not pairs:
        return
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'lens_publications'").fetchone():
        conn.executemany("UPDATE lens_publications SET digest = ? WHERE digest = ?", pairs)
    conn.executemany("UPDATE monitors SET recipe_hash = ? WHERE recipe_hash = ?", pairs)
    conn.executemany("UPDATE monitors SET draft_recipe_hash = ? WHERE draft_recipe_hash = ?", pairs)
