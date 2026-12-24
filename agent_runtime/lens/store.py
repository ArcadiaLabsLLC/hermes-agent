"""The Lens store: one SQLite file per home, ``<head home>/lens/lens.sqlite3`` (WAL).

Manual ``docs/agent-runtime-harness/lens.md#store-sign-ins-and-calls`` (``store.py``). One writer: the serve that
owns the home (the poller starts only on the socket owner), plus the RPC verbs in
that same process.

Tables: ``monitors`` (state, the sealed body + digest + revision, the open draft),
``observations`` (raw; a recorded gap is a row with ``value`` NULL and a typed
``reason``), ``rollups`` (one row per feed-minute, written by retention),
``episodes`` (the Episode JSON by id), ``receipts`` (one per Episode the exit
door admitted: the forged turn's identity, outcome and artifacts; stage L2),
``receipt_rollups`` (receipts older than ``retention.RECEIPT_RETENTION``, folded to a
count per monitor, UTC day and outcome),
``ingress_routes`` (one per push-door route: the monitor it writes, its body kind,
its mapping, its auth mode (``hmac`` | ``bearer``) and the credential reference of its
secret — never the secret; L3).

Each monitor records the verified creator at the first durable draft. The local
operator can edit any valid monitor without changing its audience. Unattributed
monitors are operator-only. Workspace selection only narrows admitted rows.

Monitor lifecycle: ``create`` writes a DRAFT (a validated manifest, not yet
running); ``seal`` freezes the draft as the next revision; ``drop_draft`` forgets a
sealed monitor's pending next revision (the sealed one keeps running); ``enable`` /
``pause`` switch polling of the sealed revision; ``retire`` stops it for good (its data
stays). Capacity is refused, never made by eviction (W13): at most
:data:`MAXIMUM_MONITORS` monitors that are not retired.

Which shared recipe a monitor is on (manual ``docs/agent-runtime-harness/lens.md#shared-recipes``) is two
marks, one per thing a monitor holds, each the semantic hash of a shelf document and never a copy
of it — written here and nowhere else:

* ``monitors.recipe_hash`` — the recipe version the SEALED revision came from (``seal``, from the
  draft's mark) or was shared as (``mark_shared``). NULL: the sealed revision never met the shelf,
  or nothing is sealed.
* ``monitors.draft_recipe_hash`` — the recipe version the PENDING DRAFT came from
  (``create``'s ``recipe_hash``, i.e. ``runtime.lens.recipe.add``). It lives exactly as long as
  that draft: ``seal`` moves it to ``recipe_hash``, ``drop_draft`` forgets it, and a hand rewrite
  of the draft keeps it. NULL: no draft, or one no recipe wrote.

A realm re-key rewrites each shelf document's ``workspace_id``, so its hash moves:
:func:`rekey_recipe_marks` moves both marks with it, on the re-key's own connection.

One mark could not say both: after an update is added over a sealed monitor, dropping its draft
must read the OLD version and sealing it the NEW one, so both hashes are held until the person
chooses (row ``RT-LENS-RECIPE-DROPPED-UPDATE-STILL-READS-ADDED``). A monitor ANSWERS one
``recipe_hash`` (:meth:`LensStore._summary`): the draft's mark while one waits, else the sealed
revision's — the version this PC's person has in hand, which is what ``recipe_shelf.recipe_state``
compares with the shelf — and ``recipe_draft``, true when that answer is the waiting draft's mark
(so ``recipe_shelf.changed_here`` never reads a sealed revision as "this recipe, changed" while
the recipe's own update waits over it).

``HERMES_HOME`` is resolved when a store is constructed, never at import.

Events (``decision_contract_registry``): every low-churn transition — a monitor's draft written,
sealed or dropped, or its state switched; an Episode opened or changing state; a receipt written or
settled — appends ``lens.monitor.changed`` / ``lens.episode.changed`` / ``lens.receipt.changed``
AFTER its transaction commits, so the stream (gated on the EventLog watermark) refreshes the
snapshot's ``lens`` section. Observations, rollups and an active Episode's ``last_seen`` /
``count`` ticks emit nothing: they land every poll.

The operator's store revision (``RT-LENS-STORE-HAS-ONE-REVISION``): ONE monotonically increasing number moved
once by every transaction that changes the store (:meth:`LensStore._db`, the single commit point;
:func:`revision.bump_store_revision` for a writer on its own connection; :func:`revision.bump_lens_revision`
for the recipe shelf's documents). Each event above, ``lens.recipe.changed`` and every ``runtime.lens.*``
answer carry it as ``store_revision``: 0 new messages, one integer on the ones already sent.

Push: each event above also calls ``changes.lens_changed``, which the serve's ``publish_lens_change`` turns into one
``runtime.lens.changed {store_revision, kind, monitor_id}`` notice to the connections that called
``runtime.lens.subscribe`` (RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME).

The file is split by job, one module each: ``store_values`` (the limits, enums, refusals and the clock),
``store_schema`` (the one open of the file: schema, lock, commit point), ``store_monitors``,
``store_observations``, ``store_episodes``, ``store_receipts`` and ``store_routes`` (one table family each, as
row classes). :class:`LensStore` composes the row classes over :func:`store_schema.open_store_db`.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .revision import read_store_revision
from .store_episodes import EpisodeRows
from .store_monitors import MonitorRows
from .store_observations import ObservationRows
from .store_receipts import ReceiptRows
from .store_routes import RouteRows
from .store_schema import open_store_db, _lock_for
from .store_owner import LensPrincipal
from .store_values import MonitorState, default_path

__layer__ = "stores"


class LensStore(MonitorRows, ObservationRows, EpisodeRows, ReceiptRows, RouteRows):
    def __init__(self, path: Path | None = None, *, event_log: Any = None,
                 principal: LensPrincipal = LensPrincipal(None)) -> None:
        # Internal jobs own the home. RPCs and persona tools always bind an explicit principal.
        self.principal = principal
        self.path = Path(path) if path is not None else default_path()
        self._event_log = event_log

    def locked(self):
        """Serialize a store operation spanning SQLite and an external resource."""
        return _lock_for(self.path)

    def owner_of(self, monitor_id: str, *, conn: sqlite3.Connection | None = None) -> str | None:
        if conn is not None:
            return self._required(conn, monitor_id)["client_scope"]
        with self._db() as db:
            return self.owner_of(monitor_id, conn=db)

    def require_parent(self, conn: sqlite3.Connection, monitor_id: str) -> None:
        """Only the operator may inspect detached orphan data."""
        if self.principal.scope is not None:
            self.owner_of(monitor_id, conn=conn)

    def _changed(self, event_type: str, *, owner: Any = ..., **payload: Any) -> None:
        """Append one Lens transition event; never raises (``store_events.emit_store_event``)."""

        from agent_runtime.store import EventLog
        from agent_runtime.store import emit_store_event

        if self._event_log is None:
            self._event_log = EventLog()
        revision = self.store_revision()
        emit_store_event(self._event_log, event_type, payload | {"store_revision": revision}, domain="lens")
        # The push to subscribed connections (``runtime.lens.changed``): ids and the revision, no Lens data,
        # heard only by the accounts that may read the monitor.
        monitor_id = payload.get("monitor_id")
        if owner is ...:
            self.announce_change(event_type.split(".")[1], monitor_id, revision=revision)
        else:
            from .changes import lens_changed

            lens_changed(event_type.split(".")[1], revision, monitor_id, owner)

    def announce_reading(self, monitor_id: str) -> None:
        """Push ``runtime.lens.changed`` kind ``reading`` for readings already written for ``monitor_id``.

        No event: observations land every poll, so the writer calls this once per pass, never per row."""

        self.announce_change("reading", monitor_id)

    def announce_change(self, kind: str, monitor_id: str | None, *, revision: int | None = None) -> None:
        """Invalidate subscribers entitled to read this committed change."""
        from .changes import lens_changed

        lens_changed(kind, self.store_revision() if revision is None else revision,
                     monitor_id, self._monitor_owner(monitor_id))

    def _monitor_owner(self, monitor_id: str | None) -> str | None:
        """The account that created ``monitor_id`` (``None`` for none or no monitor), or
        :data:`changes.UNREADABLE_OWNER` when it cannot be read: the push then fails closed."""

        from .changes import UNREADABLE_OWNER

        if not monitor_id:
            return None
        try:
            with self._db() as conn:
                row = self._row(conn, monitor_id)
        except Exception:  # health: allow BLE001 -- the write already landed; its push fails closed
            return UNREADABLE_OWNER
        return UNREADABLE_OWNER if row is None else row["client_scope"]

    def exists(self) -> bool:
        return self.path.is_file()

    def sealed_manifest(self, monitor_id: str) -> dict[str, Any] | None:
        """What a person last sealed for this monitor, or None: never sealed, unknown here, or retired."""

        for monitor in self.monitors():
            if monitor["monitor_id"] == monitor_id and monitor["state"] != MonitorState.RETIRED.value:
                return monitor["sealed"] and monitor["sealed"]["manifest"]
        return None

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """THE commit point: every Lens write runs in one of these transactions, and a transaction
        that changed any row moves the store revision once, inside the same transaction (``RT-LENS-STORE-HAS-ONE-REVISION``)."""
        with open_store_db(self.path) as conn:
            yield conn

    def admits_event(self, payload: dict) -> bool:
        """Apply admission to durable event replay before the page consumes a slot."""
        from .store_values import LensStoreError

        monitor_id = payload.get("monitor_id")
        if not isinstance(monitor_id, str) or not self.exists():
            return False
        try:
            self.owner_of(monitor_id)
        except (LensStoreError, sqlite3.Error):
            return False
        return True

    def visible_revision(self) -> int:
        from .revision import read_visible_revision

        return read_visible_revision(self.path, self.principal.scope)

    def store_revision(self) -> int:
        """The Lens store revision (:func:`bump_store_revision`): 0 for a store never written."""

        return read_store_revision(self.path)

    def connection(self):
        """The guarded connection, for retention (the one other writer of these tables)."""

        return self._db()
