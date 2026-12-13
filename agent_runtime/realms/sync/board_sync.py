"""Realm-sync for the Mission Board: per-card LWW with loud conflicts, no CRDT.

The shared classifier ``sync_merge.classify_three_way_pull`` implements the exhaustive decision
table in ``docs/archive/mission_control/2026-08-22-pre-consolidation/BOARD_DESIGN_2026-07-13.md`` §8. Change is
detected against a NEVER-synced baseline sidecar (the semantic content hash H,
timestamps excluded — so the deterministic default board converges instead of
conflicting). Conflicts are never silent: a sidecar in ``conflicts/`` + a
snapshot parity warning + an explicit ``resolve-conflict`` verb.

Board card files are excluded from the generic realm-sync pull overwrite
(``_destination_for_sync_path`` returns None for ``store/boards/*``); this module
owns the board pull instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, NamedTuple

from agent_runtime.board import defaults as board_models
from agent_runtime.install_roots import paths
from agent_runtime.board import board_conflict_path
from agent_runtime.board import BoardStore
from agent_runtime.store import EventLog, park_conflict_sidecar, read_sync_baseline, write_sync_baseline
from agent_runtime.vocabulary import Board, BoardCard
from agent_runtime.vocabulary import PullAction, PullDecision, classify_three_way_pull
from agent_runtime.vocabulary import from_jsonable, read_json, to_jsonable

__layer__ = "stores"

__all__ = [
    "BoardPullSummary",
    "apply_board_pull",
    "read_board_baseline",
    "update_board_baseline_after_sync",
]


# --- baseline sidecar (never synced, never published) --------------------


def read_board_baseline(realm_id: str) -> dict[str, str]:
    return read_sync_baseline(paths.board_baseline_path(realm_id))


def _card_key(board_id: str, card_id: str) -> str:
    return f"{board_id}:card:{card_id}"


def _board_key(board_id: str) -> str:
    return f"{board_id}:board"


# --- publish baseline update ---------------------------------------------


def update_board_baseline_after_sync(realm_id: str, board_ids: list[str]) -> None:
    """Record H for every active board+card of the given boards as the new
    baseline (called after a successful publish OR pull)."""

    store = BoardStore()
    baseline = read_board_baseline(realm_id)
    before = dict(baseline)
    # Drop stale entries for these boards, then re-record current truth.
    prefixes = tuple(f"{board_id}:" for board_id in board_ids)
    baseline = {k: v for k, v in baseline.items() if not k.startswith(prefixes)}
    for board_id in board_ids:
        if not store.exists(board_id):
            continue
        board = store.get(board_id)
        baseline[_board_key(board_id)] = board_models.board_content_hash(board)
        for card in store.list_cards(board_id):
            baseline[_card_key(board_id, card.card_id)] = board_models.board_content_hash(card)
    # A card a pull HELD keeps the entry it had: the publish carried the team's copy of it, not this store's
    # (``realm_sync.publish_keep``, TASK-REALM-DELETE-MEETS-AN-EDIT).
    from agent_runtime.realms.sync.realm_sync.publish_keep import held_baseline_entries

    def _held(key: str) -> bool:
        board_id, _, card_id = key.partition(":card:")
        return bool(card_id) and board_id in board_ids and board_conflict_path(board_id, card_id).exists()

    baseline = held_baseline_entries(sorted(set(before) | set(baseline)), _held, before, baseline)
    write_sync_baseline(paths.board_baseline_path(realm_id), baseline)


# --- pull application ------------------------------------------------------


@dataclass(slots=True)
class BoardPullSummary:
    adopted: int = 0
    converged: int = 0
    kept_local: int = 0
    archived: int = 0
    conflicts: int = 0
    boards: list[str] = None  # type: ignore[assignment]
    #: Entities the admission guard would not admit (secret-shaped content, or a
    #: machine-shaped WIRING value). Per-entity isolation: one bad card can never
    #: abort a pull. Prose (title / description / checklist) is never
    #: portability-scanned — see ``sync_admission``.
    refused: list[dict[str, str]] = None  # type: ignore[assignment]
    #: How many PULLED card files existed in the subtree and would not decode,
    #: across every board directory in this pull. Never folded into any other
    #: count and never silently zero: a remote row this side could not read is
    #: the one input indistinguishable from "the peer deleted it".
    unreadable_remote: int = 0
    #: The delete-shaped decisions this pull declined to take because the remote
    #: board they would have been derived from was not fully readable.
    delete_fenced: list[dict[str, Any]] = None  # type: ignore[assignment]
    #: The cards this pull HELD for the member to choose (``conflicts`` is their count), each with its board,
    #: card id and why — the office summary's ``held`` twin (TASK-REALM-DELETE-MEETS-AN-EDIT). Additive.
    held: list[dict[str, str]] = None  # type: ignore[assignment]

    def as_dict(self) -> dict[str, Any]:
        return {
            "adopted": self.adopted,
            "converged": self.converged,
            "kept_local": self.kept_local,
            "archived": self.archived,
            "conflicts": self.conflicts,
            "held": list(self.held or []),
            "boards": list(self.boards or []),
            "refused": list(self.refused or []),
            "unreadable_remote": self.unreadable_remote,
            "delete_fenced": list(self.delete_fenced or []),
        }


class RemoteBoard(NamedTuple):
    """One pulled board directory as it could actually be READ.

    ``RemoteOffice``'s twin, same stake: the pull derives "the peer removed this
    card" from a card id being ABSENT from ``cards``, so a file that arrived
    intact and merely would not decode lands in exactly that absence — and a
    reader holding only the dict archives the member's own card on the strength
    of a parse error.
    """

    board: Board | None
    cards: dict[str, BoardCard]
    unreadable: int
    #: The board def existed and would not decode — distinct from "this
    #: directory has no board def", which is what ``board is None`` alone says.
    board_unreadable: bool = False


def _read_remote_board(board_dir: Path) -> RemoteBoard:
    def_path = board_dir / "board.json"
    board: Board | None = None
    board_unreadable = False
    if def_path.exists():
        try:
            board = from_jsonable(Board, read_json(def_path))
        except Exception:
            board = None
            board_unreadable = True
    cards: dict[str, BoardCard] = {}
    unreadable = 0
    cards_dir = board_dir / "cards"
    if cards_dir.exists():
        for card_path in sorted(cards_dir.glob("*.json")):
            try:
                card = from_jsonable(BoardCard, read_json(card_path))
            except Exception:
                # COUNTED, not dropped. See ``RemoteBoard``: this absence is the
                # pull's delete signal, so it may not be silent.
                unreadable += 1
                continue
            cards[card.card_id] = card
    return RemoteBoard(
        board=board, cards=cards, unreadable=unreadable, board_unreadable=board_unreadable
    )


def _refuse_remote_cards(board_id: str, remote_cards: dict, summary: BoardPullSummary) -> set[str]:
    """The pulled cards the admission door refuses, one by one: each is named on *summary* and taken
    out of *remote_cards*; the ids are returned."""

    from agent_runtime.realms.sync.sync_admission import refuse_entity

    refused: set[str] = set()
    for card_id in sorted(remote_cards):
        card_refusal = refuse_entity(_card_key(board_id, card_id), payload=to_jsonable(remote_cards[card_id]))
        if card_refusal is not None:
            summary.refused.append(card_refusal.as_dict())
            refused.add(card_id)
            remote_cards.pop(card_id, None)
    return refused


@dataclass(frozen=True, slots=True)
class _CardRow:
    """One card's three-way decision and what its arm needs to apply it."""

    store: BoardStore
    summary: BoardPullSummary
    baseline: dict[str, str]
    decision: PullDecision
    board_id: str
    card_id: str
    remote_card: BoardCard | None
    local_hash: str | None
    remote_hash: str | None
    #: The remote board's undecodable card count. Whether the REMOTE half was fully readable decides one
    #: thing only, for this board alone: whether an absent card id may be read as the peer removing it.
    unreadable_remote: int

    @property
    def key(self) -> str:
        return _card_key(self.board_id, self.card_id)


def _card_noop(row: _CardRow) -> None:
    return None


def _card_keep_local(row: _CardRow) -> None:
    row.summary.kept_local += 1


def _card_write_remote(row: _CardRow) -> None:
    remote_card = row.remote_card
    if remote_card is None:
        return
    remote_card.state = "active"
    # Same swap as the board def — the store's evented adopt arm rather than a raw write, so an adopted or
    # converged card is visible to the snapshot/serve pipeline the moment it lands.
    row.store.adopt_remote_card(remote_card, board_id=row.board_id)
    row.baseline[row.key] = row.remote_hash or board_models.board_content_hash(remote_card)
    if row.decision.reason == "converged":
        row.summary.converged += 1
    else:
        row.summary.adopted += 1


def _card_archive_local(row: _CardRow) -> None:
    if row.unreadable_remote > 0:
        # THE delete-shaped decision, and the one this pull has not earned: "remote_removed" is inferred
        # from the id being absent from a remote map we know to be short. Hold the card, name it, and leave
        # the baseline alone so a repaired pull can still converge it.
        row.summary.delete_fenced.append(
            {
                "board_id": row.board_id,
                "card_id": row.card_id,
                "reason": "unreadable_remote",
                "unreadable_remote": row.unreadable_remote,
            }
        )
        return
    try:
        # No tombstone: the REALM removed this card, not this machine. The peer's own tombstone, when it
        # wrote one, arrived with its board def as a realm-held id.
        # MUTATION: record the tombstone again and
        # test_realm_board_card_archived_by_a_pull reddens.
        row.store.archive_card(row.card_id, board_id=row.board_id, reason="remote_removed", record_tombstone=False)
        row.summary.archived += 1
    except Exception:
        pass
    row.baseline.pop(row.key, None)


def _card_conflict(row: _CardRow) -> None:
    park_conflict_sidecar(
        board_conflict_path(row.board_id, row.card_id),
        ids={"board_id": row.board_id, "card_id": row.card_id},
        kind=row.decision.reason,
        remote_field="remote_card",
        remote_body=to_jsonable(row.remote_card) if row.remote_card is not None else None,
        local_hash=row.local_hash,
        remote_hash=row.remote_hash,
    )
    row.summary.conflicts += 1
    row.summary.held.append({"board_id": row.board_id, "card_id": row.card_id, "kind": row.decision.reason})


#: The card arm's routing: the classifier's typed action -> its handler. An action missing here is a
#: KeyError, never a silent skip.
_CARD_ARMS: Mapping[PullAction, Callable[[_CardRow], None]] = {
    PullAction.NOOP: _card_noop,
    PullAction.KEEP_LOCAL: _card_keep_local,
    PullAction.WRITE_REMOTE: _card_write_remote,
    PullAction.ARCHIVE_LOCAL: _card_archive_local,
    PullAction.CONFLICT: _card_conflict,
}


def apply_board_pull(realm_id: str, subtree: Path, *, event_log: EventLog | None = None) -> BoardPullSummary:
    """Apply the per-card decision table across every board in the pulled realm
    subtree. Updates the baseline for converged/adopted cards, archives remote
    -removed cards (never deletes), and writes loud conflict sidecars. Never a
    silent overwrite of local changes.
    """

    from agent_runtime.realms.sync.sync_admission import refuse_entity

    store = BoardStore(event_log=event_log)
    baseline = read_board_baseline(realm_id)
    summary = BoardPullSummary(boards=[], refused=[], delete_fenced=[], held=[])
    boards_root = subtree / "store" / "boards"
    if not boards_root.exists():
        return summary

    for board_dir in sorted(p for p in boards_root.iterdir() if p.is_dir()):
        remote = _read_remote_board(board_dir)
        remote_board, remote_cards = remote.board, remote.cards
        summary.unreadable_remote += remote.unreadable
        if remote_board is None:
            if remote.board_unreadable:
                # A directory whose board def will not decode names no board, so
                # nothing here can be attributed — but it is a real remote board
                # this pull did not apply, and the count says so.
                summary.unreadable_remote += 1
            continue
        board_id = remote_board.board_id
        # Admission scan (defect (b), 2026-07-25): board files are excluded from
        # the generic pull loop, so ``_assert_no_secret_artifacts`` never saw
        # them. A board def that will not pass the door refuses WHOLE (its cards
        # have nowhere to live); a single bad card refuses alone.
        board_refusal = refuse_entity(_board_key(board_id), payload=to_jsonable(remote_board))
        if board_refusal is not None:
            summary.refused.append(board_refusal.as_dict())
            continue
        refused_card_ids = _refuse_remote_cards(board_id, remote_cards, summary)
        summary.boards.append(board_id)

        local_board = store.get(board_id) if store.exists(board_id) else None
        local_cards: dict[str, BoardCard] = {}
        archived_ids: set[str] = set()
        if local_board is not None:
            # This machine's OWN archives only: a card the realm archived here
            # (a peer's tombstone, a removal an earlier pull applied) is not
            # ``locally_archived``, so the realm bringing it back brings it back.
            # MUTATION: read ``local_board.archived_card_ids`` and
            # test_realm_board_card_archived_by_a_pull reddens.
            archived_ids = store.own_archived_card_ids(board_id)
            for card in store.list_cards(board_id):
                local_cards[card.card_id] = card

        # Board def: file-granular LWW (keep-local-wins on both-changed for v1;
        # a column deleted remotely surfaces as the launcher "Unassigned" lane).
        board_key = _board_key(board_id)
        local_board_hash = board_models.board_content_hash(local_board) if local_board is not None else None
        remote_board_hash = board_models.board_content_hash(remote_board)
        board_decision = classify_three_way_pull(local_board_hash, remote_board_hash, baseline.get(board_key))
        if board_decision.action == PullAction.WRITE_REMOTE or local_board is None:
            # Through the STORE's adopt verb, not a raw ``atomic_json_write``:
            # the bytes are identical and the write now emits, so a pull that
            # gives this member a board (or a new column taxonomy) reaches the
            # live lane instead of landing silently on disk. See
            # ``BoardStore.adopt_remote_board``.
            store.adopt_remote_board(remote_board)
            baseline[board_key] = remote_board_hash

        # Cards: the union of local-active and remote card ids. A REFUSED card is
        # excluded outright — treating it as "absent remotely" would archive the
        # member's own copy, turning a hostile payload into a local deletion.
        for card_id in sorted((set(local_cards) | set(remote_cards) | archived_ids) - refused_card_ids):
            local_card = local_cards.get(card_id)
            remote_card = remote_cards.get(card_id)
            local_hash = board_models.board_content_hash(local_card) if local_card is not None else None
            remote_hash = board_models.board_content_hash(remote_card) if remote_card is not None else None
            decision = classify_three_way_pull(
                local_hash,
                remote_hash,
                baseline.get(_card_key(board_id, card_id)),
                locally_archived=card_id in archived_ids,
            )
            row = _CardRow(
                store, summary, baseline, decision, board_id, card_id, remote_card, local_hash, remote_hash, remote.unreadable
            )
            _CARD_ARMS[decision.action](row)

    write_sync_baseline(paths.board_baseline_path(realm_id), baseline)
    return summary
