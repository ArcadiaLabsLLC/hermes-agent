"""The values every Lens store module and its callers share.

The store's limits (:data:`MAXIMUM_MONITORS` and the rest), the :class:`MonitorState` a monitor is in,
the :class:`StoreRefusal` reasons and :class:`LensStoreError` that carries them, the
:class:`ReceiptOutcome` an Episode's receipt settles as, the Lens directory and store path, and the
millisecond clock. Nothing here opens the store file: ``store_schema`` does that, and the row modules
(``store_monitors``, ``store_observations``, ``store_episodes``, ``store_receipts``, ``store_routes``)
read and write it.
"""

from __future__ import annotations

from datetime import datetime, UTC
from enum import Enum
from pathlib import Path

from .wire_value import LensRefusal, RefusalKind

__layer__ = "stores"

__all__ = [
    "CAPPED_OUTCOMES",
    "FORGE_FAILED_PREFIX",
    "IN_WORKSPACE",
    "MAXIMUM_MONITORS",
    "MAXIMUM_PROPOSALS",
    "MAXIMUM_PROPOSALS_PER_PERSONA",
    "MAXIMUM_RANGE_MS",
    "MAXIMUM_RANGE_ROWS",
    "MAXIMUM_RECEIPTS",
    "MAXIMUM_ROUTES",
    "NOT_FOUND_REFUSALS",
    "PROPOSALS_EXPIRED_RECEIPT",
    "PROPOSAL_TTL_MS",
    "SERIES_SCHEMA",
    "LensStoreError",
    "MonitorState",
    "ReceiptOutcome",
    "StoreRefusal",
    "default_path",
    "from_ms",
    "lens_root",
    "now_ms",
    "to_ms",
]

#: The served rows' workspace filter: a monitor's own ``workspace_id`` (``store_scope``).
IN_WORKSPACE = "monitor_id IN (SELECT monitor_id FROM monitors WHERE workspace_id = ?)"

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
    #: ``runtime.lens.undo`` on an id no action receipt carries.
    ACTION_NOT_FOUND = "action_not_found"
    #: ``runtime.lens.undo`` on an action with no before image, or one that never ran.
    ACTION_CANNOT_BE_UNDONE = "action_cannot_be_undone"
    #: ``runtime.lens.undo`` on an action already undone.
    ACTION_ALREADY_UNDONE = "action_already_undone"
    #: ``runtime.lens.undo`` on a file that is not as the action left it (edited, deleted or written again since).
    ACTION_FILE_CHANGED = "action_file_changed"
    #: ``credential.set``: no monitor names the ref / monitors name it at several addresses.
    CREDENTIAL_STORE_UNREADABLE = "credential_store_unreadable"
    CREDENTIAL_HOST_UNKNOWN = "credential_host_unknown"
    CREDENTIAL_HOST_AMBIGUOUS = "credential_host_ambiguous"


#: The refusals a reader answers as "not found" (the rest are conflicts).
NOT_FOUND_REFUSALS = frozenset({StoreRefusal.NOT_FOUND, StoreRefusal.RECEIPT_NOT_FOUND,
                                StoreRefusal.ROUTE_NOT_FOUND, StoreRefusal.EPISODE_NOT_FOUND,
                                StoreRefusal.PROPOSAL_NOT_FOUND, StoreRefusal.ACTION_NOT_FOUND})


class ReceiptOutcome(str, Enum):
    """How the exit door settled one Episode (``lens.md#episodes-and-the-exit-door``).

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
    #: is the report (``lens/budget.py``, manual ``docs/agent-runtime-harness/lens.md#budgets``).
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



def now_ms() -> int:
    return to_ms(datetime.now(UTC))
