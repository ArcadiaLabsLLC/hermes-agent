"""The Lens store: one SQLite file per home, ``<head home>/lens/lens.sqlite3`` (WAL).

Plan ``eternia-lens-in-hermes.md`` §3 (``store.py``). One writer: the serve that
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

Monitor lifecycle: ``create`` writes a DRAFT (a validated manifest, not yet
running); ``seal`` freezes the draft as the next revision; ``drop_draft`` forgets a
sealed monitor's pending next revision (the sealed one keeps running); ``enable`` /
``pause`` switch polling of the sealed revision; ``retire`` stops it for good (its data
stays). Capacity is refused, never made by eviction (W13): at most
:data:`MAXIMUM_MONITORS` monitors that are not retired.

Which shared recipe a monitor is on (plan ``planned/lens-shared-recipes-2026-11-15.md`` §4) is two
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

Store revision (``RT-LENS-STORE-HAS-ONE-REVISION``): ONE monotonically increasing number moved
once by every transaction that changes the store (:meth:`LensStore._db`, the single commit point;
:func:`revision.bump_store_revision` for a writer on its own connection; :func:`revision.bump_lens_revision`
for the recipe shelf's documents). Each event above, ``lens.recipe.changed`` and every ``runtime.lens.*``
answer carry it as ``store_revision``: 0 new messages, one integer on the ones already sent.

Push: each event above also calls ``changes.lens_changed``, which the serve's ``publish_lens_change`` turns into one
``runtime.lens.changed {store_revision, kind, monitor_id}`` notice to the connections that called
``runtime.lens.subscribe`` (RT-PKG-ETERNIA-HEARS-WHEN-THE-LENS-CHANGES-WITHOUT-THE-FRAME).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, UTC
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterator

from .episode import Episode
from .store_episode_rows import canonical_body, episode_body, episode_state_moves, stale_pairs, write_episode
from .store_receipt_rows import (RECEIPT_COLUMNS as _RECEIPT_COLUMNS, RECEIPT_READ as _RECEIPT_READ,
                                 add_rules_check_columns, insert_receipts, receipt_json as _receipt_json,
                                 receipt_row as _receipt_row, settle_receipts_full)
from .feed import Observation
from .manifest import read_manifest
from .revision import bump_store_revision, read_store_revision
from .seal import SealedManifest, seal_manifest
from .wire_value import LensRefusal, RefusalKind, WireError, WireRefusal, canonical_bytes

#: The served rows' workspace filter: a monitor's own ``workspace_id`` (``store_scope``).
_IN_WORKSPACE = "monitor_id IN (SELECT monitor_id FROM monitors WHERE workspace_id = ?)"

__layer__ = "stores"

MAXIMUM_MONITORS = 64
#: The most never-sealed drafts that may stand when ``lens_propose`` adds one
#: (``create(..., proposal=True)``): a persona can never fill :data:`MAXIMUM_MONITORS`
#: with proposals, so the operator's own create keeps the rest.
MAXIMUM_PROPOSALS = 8
#: The most of those one persona instance may hold (``create(..., proposer=...)``; the calling
#: persona is the live turn's, never a wire key): one persona cannot take every proposal slot.
MAXIMUM_PROPOSALS_PER_PERSONA = 3
#: A proposal draft neither sealed nor edited by the operator for this long is retired
#: (the lifecycle's own discard for a never-sealed monitor) on the next ``create``.
PROPOSAL_TTL_MS = 7 * 24 * 60 * 60 * 1000
#: The receipt an expiry leaves (observability is a log receipt, never a wire key).
PROPOSALS_EXPIRED_RECEIPT = "[LensProposalsExpired] retired=%d ids=%s"
#: The receipts fence (W13): at it, ``save_receipt`` folds the expired receipts inline first
#: (``retention.fold_receipts``); still full, the Episode is SETTLED with ``turn_id``
#: ``receipts_full`` and no receipt row, so it is never owed forever.
MAXIMUM_RECEIPTS = 50_000
#: Push-door routes are refused past this many (W13).
MAXIMUM_ROUTES = 64
#: The longest range one series read may span (the raw window is 24 h; rollups cover 7 d).
MAXIMUM_RANGE_MS = 7 * 24 * 60 * 60 * 1000
#: The most raw rows one series read answers (``runtime.lens.range``; ``lens_read`` asks fewer).
MAXIMUM_RANGE_ROWS = 10_000
SERIES_SCHEMA = "lens-range-v1"
_LOCK = threading.RLock()
logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS monitors (
  monitor_id TEXT PRIMARY KEY, state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
  digest TEXT, body BLOB, draft BLOB, updated_ms INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS observations (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, sequence INTEGER NOT NULL,
  observed_ms INTEGER NOT NULL, received_ms INTEGER NOT NULL, value REAL, reason TEXT NOT NULL,
  http_status INTEGER, PRIMARY KEY (monitor_id, feed_id, sequence));
CREATE INDEX IF NOT EXISTS observations_by_time ON observations (monitor_id, feed_id, observed_ms);
CREATE TABLE IF NOT EXISTS feed_sequences (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, last INTEGER NOT NULL, PRIMARY KEY (monitor_id, feed_id));
CREATE TABLE IF NOT EXISTS rollups (
  monitor_id TEXT NOT NULL, feed_id TEXT NOT NULL, minute_ms INTEGER NOT NULL, samples INTEGER NOT NULL,
  gaps INTEGER NOT NULL, minimum REAL, maximum REAL, total REAL,
  PRIMARY KEY (monitor_id, feed_id, minute_ms));
CREATE TABLE IF NOT EXISTS episodes (
  id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, rule_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
  state TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS episodes_by_rule ON episodes (monitor_id, rule_id, ordinal);
CREATE TABLE IF NOT EXISTS receipts (
  episode_id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, turn_id TEXT NOT NULL, session_id TEXT,
  started_ms INTEGER NOT NULL, finished_ms INTEGER, outcome TEXT NOT NULL,
  artifact_handles TEXT NOT NULL DEFAULT '[]', files TEXT NOT NULL DEFAULT '[]', tool_admission TEXT NOT NULL,
  digest_id TEXT, rules_verdict TEXT, decided_by TEXT, rules_check_tokens INTEGER);
CREATE INDEX IF NOT EXISTS receipts_by_monitor ON receipts (monitor_id, started_ms);
CREATE TABLE IF NOT EXISTS receipt_rollups (
  monitor_id TEXT NOT NULL, day_ms INTEGER NOT NULL, outcome TEXT NOT NULL, count INTEGER NOT NULL,
  PRIMARY KEY (monitor_id, day_ms, outcome));
CREATE TABLE IF NOT EXISTS ingress_routes (
  route_id TEXT PRIMARY KEY, monitor_id TEXT NOT NULL, kind TEXT NOT NULL, secret_ref TEXT NOT NULL,
  mapping TEXT NOT NULL, created_ms INTEGER NOT NULL, auth TEXT NOT NULL DEFAULT 'hmac');
"""


class MonitorState(str, Enum):
    DRAFT = "draft"
    ENABLED = "enabled"
    PAUSED = "paused"
    RETIRED = "retired"


class StoreRefusal(str, Enum):
    NOT_FOUND = "monitor_not_found"
    CAPACITY = "capacity_refused"
    NO_DRAFT = "no_draft"
    NOT_SEALED = "not_sealed"
    RETIRED = "monitor_retired"
    RECEIPT_NOT_FOUND = "receipt_not_found"
    RECEIPTS_FULL = "receipts_full"
    ROUTE_NOT_FOUND = "route_not_found"
    ROUTES_FULL = "routes_full"
    #: ``lens_propose`` never writes over a monitor that already exists (L4.2).
    EXISTS = "monitor_exists"
    #: ``lens_propose`` refused: :data:`MAXIMUM_PROPOSALS` never-sealed drafts already wait.
    PROPOSALS_FULL = "proposals_full"
    EPISODE_NOT_FOUND = "episode_not_found"
    #: ``runtime.lens.episode.decide`` on an Episode already closed or resolved.
    EPISODE_SETTLED = "episode_settled"
    #: ``lens_propose_repair`` on a feed with no open ``source_broken:<feed_id>`` Episode.
    SOURCE_NOT_BROKEN = "source_not_broken"
    #: ``lens_propose_repair`` over a monitor whose next-revision draft already waits for the operator.
    DRAFT_PENDING = "draft_pending"
    #: ``runtime.lens.episode.decide`` lost every compare-and-set to other writers of the Episode.
    EPISODE_CONTENDED = "episode_contended"
    #: ``runtime.lens.episode.close`` on an open Episode whose monitor still observes it.
    EPISODE_NOT_ORPHANED = "episode_not_orphaned"
    #: ``runtime.lens.proposal.answer`` on an id no act proposal carries.
    PROPOSAL_NOT_FOUND = "proposal_not_found"
    #: ``runtime.lens.proposal.answer`` on a proposal already approved, denied or expired.
    PROPOSAL_SETTLED = "proposal_settled"
    #: An approval whose Episode ran no chat to follow up in.
    EPISODE_HAS_NO_CHAT = "episode_has_no_chat"
    #: ``runtime.lens.seal`` by a scoped client of a monitor another account sealed (``store_owner``).
    OWNER_CHANGED = "conversation_owner_changed"
    #: ``runtime.lens.undo`` on an id no action receipt carries.
    ACTION_NOT_FOUND = "action_not_found"
    #: ``runtime.lens.undo`` on an action with no before image, or one that never ran.
    ACTION_CANNOT_BE_UNDONE = "action_cannot_be_undone"
    #: ``runtime.lens.undo`` on an action already undone.
    ACTION_ALREADY_UNDONE = "action_already_undone"
    #: ``credential.set``: no monitor names the ref / monitors name it at several addresses.
    CREDENTIAL_HOST_UNKNOWN = "credential_host_unknown"
    CREDENTIAL_HOST_AMBIGUOUS = "credential_host_ambiguous"


#: The refusals a reader answers as "not found" (the rest are conflicts).
NOT_FOUND_REFUSALS = frozenset({StoreRefusal.NOT_FOUND, StoreRefusal.RECEIPT_NOT_FOUND,
                                StoreRefusal.ROUTE_NOT_FOUND, StoreRefusal.EPISODE_NOT_FOUND,
                                StoreRefusal.PROPOSAL_NOT_FOUND, StoreRefusal.ACTION_NOT_FOUND})


class ReceiptOutcome(str, Enum):
    """How the exit door settled one Episode (plan p10-agent §5.2 decision 6).

    ``forging`` is the receipt written BEFORE the turn runs; the turn's end moves it
    to ``forged`` or ``forge_failed:<reason>`` (:data:`FORGE_FAILED_PREFIX`)."""

    FORGING = "forging"
    FORGED = "forged"
    NOTIFIED = "notified"
    SKIPPED_SEVERITY = "skipped_severity"
    CAPPED = "capped"
    #: W6: the rule's previous receipt is inside the monitor's ``cooldown_ms`` — no turn.
    COOLED = "cooled"
    #: W6: the turn would pass the global ``daily_turn_budget`` — downgraded to a notification.
    NOTIFIED_OVER_BUDGET = "notified_over_budget"
    #: The monitor's rules check (``rules_check.py``) denied the investigate turn, or was unsure or failed.
    NOTIFIED_BY_RULES = "notified_by_rules"
    #: W6: a member of a digest; its leader's receipt carries the outcome, all share ``turn_id``.
    DIGESTED = "digested"
    #: The stored Episode stopped being owed (a decision, a snooze) after the door read it — no turn.
    SKIPPED_DECIDED = "skipped_decided"
    #: The investigate turn ran until its token or call budget was spent, then landed: the reply so far
    #: is the report (``lens/budget.py``, design ``lens-act-and-safe-investigate.md`` §3).
    BUDGET_SPENT = "budget_spent"


FORGE_FAILED_PREFIX = "forge_failed:"
#: The outcomes ``daily_turn_cap`` counts: a turn run, running, or a notification sent.
CAPPED_OUTCOMES = (ReceiptOutcome.FORGING.value, ReceiptOutcome.FORGED.value, ReceiptOutcome.NOTIFIED.value,
                   ReceiptOutcome.NOTIFIED_OVER_BUDGET.value, ReceiptOutcome.BUDGET_SPENT.value,
                   ReceiptOutcome.NOTIFIED_BY_RULES.value)


class LensStoreError(LensRefusal):
    """The store refused: ``reason`` is a :class:`StoreRefusal`."""

    reasons = StoreRefusal
    summary = "The Lens store refused the request."
    refused_as = RefusalKind.CONFLICT
    not_found_reasons = NOT_FOUND_REFUSALS


def lens_root() -> Path:
    """The ONE Lens directory every Lens reader and writer opens (RT-LENS-READ-PERSONA-HOME).

    The runtime root's head home (the serve's), never the turn's profile home: a
    ``lens_read`` / ``lens_propose`` inside a persona turn runs under
    ``profiles/<agent>`` and used to open (and create) an empty store there,
    answering ``monitor_not_found`` for a monitor the poller and Mission Control
    read fine. Resolved on the process chat-scope ladder (relay → env
    ``HERMES_HEAD_HOME`` → shared-root pointer → config declaration → ambient), so
    an un-headed process degrades to its own home exactly as before."""

    from agent_runtime.chats import resolve_process_chat_scope

    return resolve_process_chat_scope().head_home / "lens"


def default_path() -> Path:
    return lens_root() / "lens.sqlite3"


def to_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _now_ms() -> int:
    return to_ms(datetime.now(UTC))


class LensStore:
    def __init__(self, path: Path | None = None, *, event_log: Any = None) -> None:
        self.path = Path(path) if path is not None else default_path()
        self._event_log = event_log

    def _changed(self, event_type: str, **payload: Any) -> None:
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
        self.announce_change(event_type.split(".")[1], monitor_id, revision=revision)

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
        """The account that sealed ``monitor_id`` (``None`` for none or no monitor), or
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

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """THE commit point: every Lens write runs in one of these transactions, and a transaction
        that changed any row moves the store revision once, inside the same transaction (``RT-LENS-STORE-HAS-ONE-REVISION``)."""
        with _LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(_SCHEMA)
                _add_route_auth(conn)
                _add_proposal_columns(conn)
                _add_observation_revision(conn)
                _add_receipt_digest(conn)
                add_rules_check_columns(conn)
                _add_workspace_column(conn)
                _add_budget_tables(conn)
                _add_action_tables(conn)
                _add_owner_column(conn)
                _add_recipe_hash(conn)
                with conn:
                    before = conn.total_changes
                    yield conn
                    if conn.total_changes != before:
                        bump_store_revision(conn)
            finally:
                conn.close()

    def store_revision(self) -> int:
        """The Lens store revision (:func:`bump_store_revision`): 0 for a store never written."""

        return read_store_revision(self.path)

    # --- monitors -------------------------------------------------------------

    def _row(self, conn: sqlite3.Connection, monitor_id: str) -> sqlite3.Row | None:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM monitors WHERE monitor_id = ?", (monitor_id,)).fetchone()

    def create(self, manifest: Any, *, proposal: bool = False, proposer: str | None = None,
               workspace_id: str | None = None, recipe_hash: str | None = None) -> dict[str, Any]:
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
            _expire_proposals(conn, _now_ms())
            row = self._row(conn, doc["monitor_id"])
            if row is None:
                live = conn.execute("SELECT COUNT(*) FROM monitors WHERE state != ?", (MonitorState.RETIRED.value,))
                if live.fetchone()[0] >= MAXIMUM_MONITORS:
                    raise LensStoreError(StoreRefusal.CAPACITY)
                if proposal:
                    _proposal_room(conn, proposer)
                conn.execute("INSERT INTO monitors (monitor_id, state, draft, updated_ms, proposed, proposed_by, "
                             "workspace_id, draft_recipe_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (doc["monitor_id"], MonitorState.DRAFT.value, canonical_bytes(doc), _now_ms(),
                              int(proposal), proposer if proposal else None, workspace_id, recipe_hash))
            elif row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            elif recipe_hash is not None and row["workspace_id"] != workspace_id:
                raise LensStoreError(StoreRefusal.EXISTS)
            elif proposal:
                conn.execute("UPDATE monitors SET draft = ?, updated_ms = ? WHERE monitor_id = ?",
                             (canonical_bytes(doc), _now_ms(), doc["monitor_id"]))
            else:  # the operator's write adopts a proposal: never expired, never a persona's share
                conn.execute("UPDATE monitors SET draft = ?, updated_ms = ?, proposed = 0, proposed_by = NULL, "
                             "draft_recipe_hash = COALESCE(?, draft_recipe_hash) WHERE monitor_id = ?",
                             (canonical_bytes(doc), _now_ms(), recipe_hash, doc["monitor_id"]))
        self._changed("lens.monitor.changed", monitor_id=doc["monitor_id"], change="draft")
        return self.get(doc["monitor_id"])

    def seal(self, monitor_id: str, *, client_scope: str | None = None) -> dict[str, Any]:
        """Freeze the draft as the next revision. ``client_scope``: the account the server verified
        for the sealing request (``conversation_owner.checked_client_scope``), recorded as the monitor's owner.
        A recipe's draft hands its mark to the revision it becomes; any other draft leaves the mark."""

        from .store_owner import owner_for_seal

        with self._db() as conn:
            row = self._required(conn, monitor_id)
            if row["draft"] is None:
                raise LensStoreError(StoreRefusal.NO_DRAFT)
            owner = owner_for_seal(row, client_scope)
            sealed = seal_manifest(json.loads(row["draft"]), revision=int(row["revision"]) + 1)
            conn.execute("UPDATE monitors SET revision = ?, digest = ?, body = ?, draft = NULL, updated_ms = ?, "
                         "client_scope = ?, recipe_hash = COALESCE(draft_recipe_hash, recipe_hash), "
                         "draft_recipe_hash = NULL WHERE monitor_id = ?",
                         (sealed.revision, sealed.digest, sealed.body, _now_ms(), owner, monitor_id))
        self._changed("lens.monitor.changed", monitor_id=monitor_id, change="sealed", revision=sealed.revision)
        return self.get(monitor_id)

    def mark_shared(self, monitor_id: str, recipe_hash: str) -> None:
        """Record that this monitor's sealed revision IS the workspace's shared recipe of that hash
        (``runtime.lens.recipe.share``, the publisher's own monitor). Changes nothing else."""

        with self._db() as conn:
            self._required(conn, monitor_id)
            conn.execute("UPDATE monitors SET recipe_hash = ? WHERE monitor_id = ?", (recipe_hash, monitor_id))

    def drop_draft(self, monitor_id: str) -> dict[str, Any]:
        """Forget a SEALED monitor's pending next-revision draft; the sealed revision and its
        state stand (``runtime.lens.draft.drop``), and a recipe's draft takes its mark with it. A
        monitor never sealed has nothing to fall back to and is refused ``not_sealed`` — ``retire``
        discards that proposal."""

        with self._db() as conn:
            row = self._required(conn, monitor_id)
            if row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            if row["draft"] is None:
                raise LensStoreError(StoreRefusal.NO_DRAFT)
            if row["body"] is None:
                raise LensStoreError(StoreRefusal.NOT_SEALED)
            conn.execute("UPDATE monitors SET draft = NULL, draft_recipe_hash = NULL, updated_ms = ? "
                         "WHERE monitor_id = ?", (_now_ms(), monitor_id))
        self._changed("lens.monitor.changed", monitor_id=monitor_id, change="draft_dropped")
        return self.get(monitor_id)

    def set_state(self, monitor_id: str, state: MonitorState) -> dict[str, Any]:
        with self._db() as conn:
            row = self._required(conn, monitor_id)
            if row["state"] == MonitorState.RETIRED.value:
                raise LensStoreError(StoreRefusal.RETIRED)
            if state is not MonitorState.RETIRED and row["body"] is None:
                raise LensStoreError(StoreRefusal.NOT_SEALED)
            conn.execute("UPDATE monitors SET state = ?, updated_ms = ? WHERE monitor_id = ?",
                         (state.value, _now_ms(), monitor_id))
        self._changed("lens.monitor.changed", monitor_id=monitor_id, change="state", state=state.value)
        if state is MonitorState.RETIRED:  # stopped for good: its open Episodes can never move again
            from .store_scope import close_orphans

            close_orphans(self, datetime.now(UTC), monitor_ids=(monitor_id,))
        return self.get(monitor_id)

    def _required(self, conn: sqlite3.Connection, monitor_id: str) -> sqlite3.Row:
        row = self._row(conn, monitor_id)
        if row is None:
            raise LensStoreError(StoreRefusal.NOT_FOUND)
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
            row = self._required(conn, monitor_id)
        return self._summary(row)

    def _summary(self, row: sqlite3.Row) -> dict[str, Any]:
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
        }

    def monitors(self, *, states: tuple[MonitorState, ...] | None = None) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM monitors ORDER BY monitor_id").fetchall()
        wanted = None if states is None else {s.value for s in states}
        return [self._summary(row) for row in rows if wanted is None or row["state"] in wanted]

    # --- observations ---------------------------------------------------------

    def record(self, monitor_id: str, feed_id: str, *, observed_at: datetime, received_at: datetime,
               value: float | None, reason: str, http_status: int | None = None) -> Observation:
        """Append one observation (``value`` None is a recorded gap). Sequence is per feed; ``revision``
        is the monitor's sealed revision as the row is written (W1 provenance; NULL when none is sealed)."""

        with self._db() as conn:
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

    def connection(self):
        """The guarded connection, for retention (the one other writer of these tables)."""

        return self._db()

    # --- episodes -------------------------------------------------------------

    def latest_episode(self, monitor_id: str, rule_id: str) -> Episode | None:
        with self._db() as conn:
            row = conn.execute("SELECT body FROM episodes WHERE monitor_id = ? AND rule_id = ? "
                               "ORDER BY ordinal DESC LIMIT 1", (monitor_id, rule_id)).fetchone()
        return None if row is None else Episode.from_json(json.loads(row[0]))

    def save_episode(self, episode: Episode, *, announce: bool = False) -> None:
        """Upsert the Episode; an event only when it is new or its state moved (never a ``last_seen`` tick),
        or when ``announce`` (the operator's decision, ``store_decisions``)."""

        self.move_episode(None, episode, announce=announce, checked=False)

    def move_episode(self, expected: Episode | None, episode: Episode, *, announce: bool = False,
                     checked: bool = True) -> bool:
        """Compare-and-set: write ``episode`` only while ``expected`` (the row its writer read; None for
        none) is still stored as read and ``episode``, when it is a new ordinal, is not yet stored. False
        means another writer moved the row first (the door's ``turn_id``, the operator's decision): re-read."""

        with self._db() as conn:
            fresh = expected is None or expected.id != episode.id
            if checked and (expected is not None and episode_body(conn, expected.id) != canonical_body(expected)
                            or fresh and episode_body(conn, episode.id) is not None):
                return False
            moved = episode_state_moves(conn, episode)
            write_episode(conn, episode)
        if moved or announce:
            self._episode_changed(episode)
        return True

    def _episode_changed(self, episode: Episode) -> None:
        self._changed("lens.episode.changed", monitor_id=episode.monitor_id, episode_id=episode.id,
                      state=episode.state.value, rule_id=episode.rule_id, ordinal=episode.ordinal)

    def episodes(self, *, monitor_id: str | None = None, states: tuple[str, ...] | None = None,
                 limit: int = 256, workspace_id: str | None = None) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        sql, args = "SELECT body FROM episodes", []
        clauses = []
        if monitor_id is not None:
            clauses.append("monitor_id = ?")
            args.append(monitor_id)
        if states:
            clauses.append(f"state IN ({','.join('?' * len(states))})")
            args.extend(states)
        if workspace_id is not None:
            clauses.append(_IN_WORKSPACE)
            args.append(workspace_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY monitor_id, rule_id, ordinal DESC LIMIT ?"
        args.append(int(limit))
        with self._db() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [json.loads(row[0]) for row in rows]

    # --- receipts -------------------------------------------------------------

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

    def finish_receipt(self, episode_id: str, *, outcome: str, finished_ms: int, session_id: str | None = None,
                       artifact_handles: list[dict[str, Any]] = (), files: list[dict[str, Any]] = ()) -> dict[str, Any]:
        """Settle a ``forging`` receipt with what the turn left."""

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
        with self._db() as conn:
            row = conn.execute(f"{_RECEIPT_READ} WHERE r.episode_id = ?", (episode_id,)).fetchone()
        if row is None:
            raise LensStoreError(StoreRefusal.RECEIPT_NOT_FOUND)
        return _receipt_json(row)

    def has_receipt(self, episode_id: str) -> bool:
        if not self.exists():
            return False
        with self._db() as conn:
            return conn.execute("SELECT 1 FROM receipts WHERE episode_id = ?", (episode_id,)).fetchone() is not None

    def receipts(self, *, monitor_id: str | None = None, limit: int = 32,
                 workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Newest first; only ``workspace_id``'s monitors when it is given."""

        if not self.exists():
            return []
        clauses, args = [], []
        if monitor_id is not None:
            clauses, args = ["r.monitor_id = ?"], [monitor_id]
        if workspace_id is not None:
            clauses.append("r." + _IN_WORKSPACE)
            args.append(workspace_id)
        sql = _RECEIPT_READ + (" WHERE " + " AND ".join(clauses) if clauses else "")
        with self._db() as conn:
            rows = conn.execute(sql + " ORDER BY r.started_ms DESC, r.episode_id LIMIT ?",
                                [*args, int(limit)]).fetchall()
        return [_receipt_json(row) for row in rows]

    def receipt_rollups(self, monitor_id: str) -> list[dict[str, Any]]:
        """The folded days of ``monitor_id``, newest first: ``{day, outcome, count}`` (``day`` UTC ms)."""

        if not self.exists():
            return []
        with self._db() as conn:
            rows = conn.execute("SELECT day_ms, outcome, count FROM receipt_rollups WHERE monitor_id = ? "
                                "ORDER BY day_ms DESC, outcome", (monitor_id,)).fetchall()
        return [{"day": day, "outcome": outcome, "count": count} for day, outcome, count in rows]

    def receipts_today(self, monitor_id: str, now: datetime) -> int:
        """Receipts that spent this monitor's ``daily_turn_cap`` on ``now``'s UTC day."""

        if not self.exists():
            return 0
        day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = to_ms(day), to_ms(day + timedelta(days=1))
        with self._db() as conn:
            return int(conn.execute(
                f"SELECT COUNT(*) FROM receipts WHERE monitor_id = ? AND started_ms >= ? AND started_ms < ? "
                f"AND outcome IN ({', '.join('?' * len(CAPPED_OUTCOMES))})",
                (monitor_id, start, end, *CAPPED_OUTCOMES)).fetchone()[0])

    # --- ingress routes (L3) --------------------------------------------------

    def save_route(self, route: dict[str, Any]) -> None:
        with self._db() as conn:
            if conn.execute("SELECT COUNT(*) FROM ingress_routes").fetchone()[0] >= MAXIMUM_ROUTES:
                raise LensStoreError(StoreRefusal.ROUTES_FULL)
            conn.execute(f"INSERT INTO ingress_routes ({', '.join(_ROUTE_COLUMNS)}) VALUES "
                         f"({', '.join('?' * len(_ROUTE_COLUMNS))})",
                         tuple(json.dumps(route[c], sort_keys=True) if c == "mapping" else route[c]
                               for c in _ROUTE_COLUMNS))

    def route(self, route_id: str) -> dict[str, Any]:
        with self._db() as conn:
            row = conn.execute(f"SELECT {', '.join(_ROUTE_COLUMNS)} FROM ingress_routes WHERE route_id = ?",
                               (route_id,)).fetchone()
        if row is None:
            raise LensStoreError(StoreRefusal.ROUTE_NOT_FOUND)
        return _route_json(row)

    def routes(self, *, monitor_id: str | None = None) -> list[dict[str, Any]]:
        if not self.exists():
            return []
        sql, args = f"SELECT {', '.join(_ROUTE_COLUMNS)} FROM ingress_routes", []
        if monitor_id is not None:
            sql, args = sql + " WHERE monitor_id = ?", [monitor_id]
        with self._db() as conn:
            rows = conn.execute(sql + " ORDER BY created_ms, route_id", args).fetchall()
        return [_route_json(row) for row in rows]

    def delete_route(self, route_id: str) -> dict[str, Any]:
        route = self.route(route_id)
        with self._db() as conn:
            conn.execute("DELETE FROM ingress_routes WHERE route_id = ?", (route_id,))
        return route


_ROUTE_COLUMNS = ("route_id", "monitor_id", "kind", "secret_ref", "mapping", "created_ms", "auth")


def _add_proposal_columns(conn: sqlite3.Connection) -> None:
    """A store written before RT-LENS-PROPOSAL-CAPACITY gains ``proposed`` / ``proposed_by``
    (its drafts read as the operator's: never expired, never counted against a persona)."""

    columns = {row[1] for row in conn.execute("PRAGMA table_info(monitors)")}
    if "proposed" not in columns:
        conn.execute("ALTER TABLE monitors ADD COLUMN proposed INTEGER NOT NULL DEFAULT 0")
    if "proposed_by" not in columns:
        conn.execute("ALTER TABLE monitors ADD COLUMN proposed_by TEXT")


def _add_observation_revision(conn: sqlite3.Connection) -> None:
    """Observations gain the sealed ``revision`` that read them (W1); older rows read NULL."""

    if "revision" not in {row[1] for row in conn.execute("PRAGMA table_info(observations)")}:
        conn.execute("ALTER TABLE observations ADD COLUMN revision INTEGER")


#: A proposal still waiting for the operator: proposed, never sealed, not retired.
_OPEN_PROPOSALS = "FROM monitors WHERE proposed = 1 AND body IS NULL AND state = 'draft'"


def _proposal_room(conn: sqlite3.Connection, proposer: str | None) -> None:
    """Refuse ``proposals_full`` when the global share or the proposer's own share is taken."""

    drafts = conn.execute("SELECT COUNT(*) FROM monitors WHERE state = ? AND body IS NULL",
                          (MonitorState.DRAFT.value,)).fetchone()[0]
    if drafts >= MAXIMUM_PROPOSALS:
        raise LensStoreError(StoreRefusal.PROPOSALS_FULL)
    if proposer and conn.execute(f"SELECT COUNT(*) {_OPEN_PROPOSALS} AND proposed_by = ?",
                                 (proposer,)).fetchone()[0] >= MAXIMUM_PROPOSALS_PER_PERSONA:
        raise LensStoreError(StoreRefusal.PROPOSALS_FULL)


def _expire_proposals(conn: sqlite3.Connection, now_ms: int) -> None:
    """Retire every open proposal untouched for :data:`PROPOSAL_TTL_MS`."""

    expired = [row[0] for row in conn.execute(f"SELECT monitor_id {_OPEN_PROPOSALS} AND updated_ms < ?",
                                              (now_ms - PROPOSAL_TTL_MS,))]
    if not expired:
        return
    conn.executemany("UPDATE monitors SET state = ?, updated_ms = ? WHERE monitor_id = ?",
                     [(MonitorState.RETIRED.value, now_ms, monitor_id) for monitor_id in expired])
    logger.info(PROPOSALS_EXPIRED_RECEIPT, len(expired), ",".join(expired[:16]))


def _add_workspace_column(conn: sqlite3.Connection) -> None:
    from .store_scope import add_workspace_column

    add_workspace_column(conn)


def _add_owner_column(conn: sqlite3.Connection) -> None:
    from .store_owner import add_owner_column

    add_owner_column(conn)


def _add_budget_tables(conn: sqlite3.Connection) -> None:
    from .budget import add_budget_tables

    add_budget_tables(conn)


def _add_action_tables(conn: sqlite3.Connection) -> None:
    from .store_actions import add_action_tables

    add_action_tables(conn)


def _add_receipt_digest(conn: sqlite3.Connection) -> None:
    """A store written before W6 digests gains ``receipts.digest_id``; its receipts read null."""

    if "digest_id" not in {row[1] for row in conn.execute("PRAGMA table_info(receipts)")}:
        conn.execute("ALTER TABLE receipts ADD COLUMN digest_id TEXT")


def _add_recipe_hash(conn: sqlite3.Connection) -> None:
    """A store written before shared recipes gains the two recipe marks; its monitors read NULL."""

    held = {row[1] for row in conn.execute("PRAGMA table_info(monitors)")}
    for column in ("recipe_hash", "draft_recipe_hash"):
        if column not in held:
            conn.execute(f"ALTER TABLE monitors ADD COLUMN {column} TEXT")


def rekey_recipe_marks(conn: sqlite3.Connection, pairs: list[tuple[str, str]]) -> None:
    """Move each ``(new, old)`` recipe mark to the re-keyed shelf document's hash, inside the realm
    re-key's own transaction (``realm_rekey_outside._rekey_lens``). The re-key rewrites each shelf
    document's ``workspace_id``, so its hash moves; without this every added or shared recipe of a
    re-keyed workspace would read ``update_available`` over the very version it runs."""

    if not pairs or not {"recipe_hash", "draft_recipe_hash"} <= {row[1] for row in conn.execute("PRAGMA table_info(monitors)")}:
        return
    conn.executemany("UPDATE monitors SET recipe_hash = ? WHERE recipe_hash = ?", pairs)
    conn.executemany("UPDATE monitors SET draft_recipe_hash = ? WHERE draft_recipe_hash = ?", pairs)


def _add_route_auth(conn: sqlite3.Connection) -> None:
    """A store written before routes carried ``auth`` gains the column; its routes read ``hmac``."""

    if "auth" not in {row[1] for row in conn.execute("PRAGMA table_info(ingress_routes)")}:
        conn.execute("ALTER TABLE ingress_routes ADD COLUMN auth TEXT NOT NULL DEFAULT 'hmac'")


def _route_json(row: tuple[Any, ...]) -> dict[str, Any]:
    out = dict(zip(_ROUTE_COLUMNS, row))
    out["mapping"] = json.loads(out["mapping"])
    return out
