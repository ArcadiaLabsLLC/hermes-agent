"""Shared 3-way pull-merge classifier for realm-synced artifact families.

Lifted VERBATIM from ``board_sync.classify_board_pull`` on 2026-07-17, when the
Mission Office family became the classifier's second consumer
(``docs/archive/mission_control/2026-08-22-pre-consolidation/OFFICE_LAYOUT_REALM_SYNC_PLAN_2026-07-17.md`` §5 —
launcher repo). ``board_sync`` re-exports the board-named aliases so its
exhaustive decision-table tests keep passing unmodified, which is the proof the
lift changed nothing.

The model: change is detected against a NEVER-synced per-realm baseline sidecar
(semantic content hash ``H``, timestamps excluded). Divergence on both sides is
a **loud conflict** — no clock, no last-writer-wins, no CRDT. The decision
table is exhaustive over (local-state × remote-state × archived-ledger).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__layer__ = "policy"


#: ``PullDecision.reason`` words a caller branches on, named beside their one
#: producer (``persona_instance_sync.pull`` reads them by name).
REASON_ARCHIVED_LOCAL = "archived_local"
REASON_ARCHIVE_VS_EDIT = "archive_vs_edit"
REASON_CONVERGED = "converged"


class PullAction(str, Enum):
    NOOP = "noop"
    WRITE_REMOTE = "write_remote"  # adopt/take-remote/converge → write remote + baseline
    KEEP_LOCAL = "keep_local"  # local changed vs unchanged remote → stays unpublished
    ARCHIVE_LOCAL = "archive_local"  # remote removed the entity → archive (never delete)
    CONFLICT = "conflict"  # both diverged / edit-vs-remove / archive-vs-edit


@dataclass(frozen=True, slots=True)
class PullDecision:
    action: PullAction
    reason: str


class SideState(Enum):
    """One side's state against the never-synced baseline (the local side alone can be archived)."""

    ARCHIVED = "archived"
    ABSENT = "absent"
    NEW = "new"
    UNCHANGED = "unchanged"
    CHANGED = "changed"


def _side_state(side_hash: str | None, baseline_hash: str | None, *, archived: bool = False) -> SideState:
    if archived:
        return SideState.ARCHIVED
    if side_hash is None:
        return SideState.ABSENT
    if baseline_hash is None:
        return SideState.NEW
    return SideState.UNCHANGED if side_hash == baseline_hash else SideState.CHANGED


_A, _N, _U, _C = SideState.ABSENT, SideState.NEW, SideState.UNCHANGED, SideState.CHANGED

#: The exhaustive table, (local state, remote state) -> decision. A remote ``new`` beside a local baseline (and the
#: reverse) cannot follow from one baseline hash; those cells keep the answer the ladder this table replaced gave.
#: A locally archived entity never comes back: the ledger blocks resurrection, and a remote EDIT is a loud conflict.
_TABLE: dict[tuple[SideState, SideState], PullDecision] = {
    **{(SideState.ARCHIVED, rs): PullDecision(PullAction.NOOP, REASON_ARCHIVED_LOCAL) for rs in (_A, _U)},
    **{(SideState.ARCHIVED, rs): PullDecision(PullAction.CONFLICT, REASON_ARCHIVE_VS_EDIT) for rs in (_N, _C)},
    (_U, _U): PullDecision(PullAction.NOOP, "unchanged"),
    (_U, _C): PullDecision(PullAction.WRITE_REMOTE, "take_remote"),
    (_U, _N): PullDecision(PullAction.WRITE_REMOTE, "take_remote"),
    (_U, _A): PullDecision(PullAction.ARCHIVE_LOCAL, "remote_removed"),
    (_C, _U): PullDecision(PullAction.KEEP_LOCAL, "unpublished"),
    (_C, _C): PullDecision(PullAction.CONFLICT, "both_changed"),
    (_C, _N): PullDecision(PullAction.CONFLICT, "both_changed"),
    (_C, _A): PullDecision(PullAction.CONFLICT, "edit_vs_remove"),
    (_N, _A): PullDecision(PullAction.KEEP_LOCAL, "new_local"),
    **{(_N, rs): PullDecision(PullAction.CONFLICT, "new_both") for rs in (_N, _U, _C)},
    (_A, _A): PullDecision(PullAction.NOOP, "absent_both"),
    **{(_A, rs): PullDecision(PullAction.WRITE_REMOTE, "adopt_remote") for rs in (_N, _U, _C)},
}
#: Both sides moved to the same content: converged, whatever the baseline says.
_CONVERGES = frozenset({(_C, _C), (_N, _N)})


def classify_three_way_pull(
    local_hash: str | None,
    remote_hash: str | None,
    baseline_hash: str | None,
    *,
    locally_archived: bool = False,
) -> PullDecision:
    """Pure per-entity pull decision. ``*_hash`` are semantic content hashes
    (timestamp/revision-excluded); ``None`` means the entity is absent on that
    side. ``locally_archived`` is the resurrection-guard ledger membership.
    """

    cell = (_side_state(local_hash, baseline_hash, archived=locally_archived), _side_state(remote_hash, baseline_hash))
    if cell in _CONVERGES and local_hash == remote_hash:
        return PullDecision(PullAction.WRITE_REMOTE, REASON_CONVERGED)
    return _TABLE[cell]


def merge_archived_ledgers(peer_keys, local_keys, *, cap: int) -> list[str]:
    """Union two resurrection-guard ledgers — peer order first, local tail.

    The classifier above reads ``locally_archived`` to refuse a resurrection,
    and this is the function that keeps that input alive across a pull. It
    lives here, beside the classifier, for the same reason the classifier does:
    the office family (``archived_actor_keys``) and the board family
    (``archived_card_ids``) are two spellings of one rule, and a rule with two
    copies is free to disagree with itself — which is exactly what happened.
    Written for the office family on 2026-08-30 (C1) and lifted here on
    2026-09-03 when the board family's ``adopt_remote_board`` took it too.

    The hole it closes: a ledger that one side can OVERWRITE guards nothing.
    Both families' adopt verbs wrote the peer's list verbatim, so a pull from a
    member that had never heard of a key this install archived silently erased
    that key's tombstone — a deletion of the exact evidence
    :func:`classify_three_way_pull` reads. Reachable, not theoretical: publish
    records the LOCAL hash as the baseline, so an install that archives and
    publishes is ``unchanged`` on its next pull, and one peer edit away from
    ``take_remote`` over its own ledger.

    Two properties, both load-bearing, neither an accident of the expression:

    * **the peer's list leads, in the peer's order.** When the local ledger is a
      subset of the peer's (the converged case, and the common one) the result is
      the peer's list byte-for-byte, so the family's content hash still matches
      the remote and a pull that changed nothing stays a no-op. Local-first
      ordering would re-hash every converged entity and hand the next pull a
      permanent "unpublished" local edit over identical content.
    * **local-only keys land at the TAIL**, which is the end the ``cap``
      truncation keeps. Under cap pressure the keys that survive are the ones
      THIS install archived — the ones whose resurrection this store is the only
      witness to.

    ``cap`` is a required argument rather than a constant here: each family owns
    its own ledger bound (``office.ARCHIVED_LEDGER_CAP``,
    ``board.ARCHIVED_LEDGER_CAP``), and a third copy in this module would
    be the same duplication this lift exists to remove.

    Deduplicated on first occurrence: neither family's local archive arm can
    produce a repeat, so a duplicate can only have arrived from a peer, and
    carrying it forward would spend cap budget on a key already guarded.

    THE PROPAGATION DIRECTION, stated because the union is what makes it total:
    a key that enters this ledger on ANY store travels — the union keeps it, the
    next publish carries it into the realm, and every member that pulls
    afterwards reads it as ``locally_archived`` and will archive that entity.
    **Writing a key into this ledger is therefore REALM-WIDE intent, not a local
    note**, and it is one-way: the ledger has no "un-tombstone" that syncs (the
    restore verbs drop the key locally, and the next pull from any peer that
    still holds it puts it back).

    The consequence neither store can currently see, recorded here rather than
    guessed at: an archive taken as a RECEIVER-SIDE REPAIR — evicting a desk or
    a card whose owner never existed on this machine, the realm-pulled orphan —
    is indistinguishable in this list from an AUTHORED delete, and the union
    exports both. Live on 2026-08-30: the Mac store's ledger holds
    ``personainst_neko_supervisor_agent_9682caf4`` from exactly such a repair
    while the actor is alive and correctly linked at its ORIGIN, a Windows store
    that has not yet pulled; the first pull after the Mac publishes will archive
    it there. That case matches the operator's intent, so the union is right as
    it stands and losing tombstones remains the worse failure. The TYPED SPLIT —
    an authored tombstone versus a local eviction that mints no realm-visible
    one — belongs with the delete lane that decides between the two verbs
    (Track A1's hermes half), not with this merge. The board family's
    ``archive_card(..., record_tombstone=False)`` is that split's near half,
    already shipped: a ledger entry withheld never reaches this union at all.

    Both families now record the RECEIVING half of the split too:
    :func:`merge_archived_ledgers_by_origin` keeps apart the keys the realm put
    in a member's ledger (recorded by ``agent_runtime.realms.membership.realm_held``, one helper
    for the office and the board), so a tombstone the realm drops leaves the
    member as well, and only this machine's own deletes block a resurrection. The
    one-way paragraph above is still true of an OWN key.
    """

    merged: list[str] = []
    seen: set[str] = set()
    for key in (*(peer_keys or ()), *(local_keys or ())):
        text = str(key)
        if text in seen:
            continue
        seen.add(text)
        merged.append(text)
    return merged[-cap:]


def merge_archived_ledgers_by_origin(
    peer_keys, local_keys, realm_held, *, cap: int
) -> tuple[list[str], set[str]]:
    """:func:`merge_archived_ledgers`, with WHO archived each key kept apart.

    ``realm_held`` is the part of ``local_keys`` the realm put there (a peer's
    tombstone adopted on an earlier pull); the rest is this machine's own. The
    union keeps every OWN key, exactly as before, and keeps a realm-held key only
    while the peer still carries it: a tombstone the realm dropped (a teammate
    restored the desk) leaves here too, so the classifier never reads it as
    ``locally_archived`` and the restored desk comes back
    (RT-REALM-MEMBER-DESK-ARCHIVED-BY-A-PULL-BLOCKS-THE-AGENT-COMING-BACK).

    Returns ``(merged, realm_held)``: the new ledger, and which of its keys are
    the realm's — every key the peer carries that this machine did not archive
    itself. With an empty ``realm_held`` the ledger is
    :func:`merge_archived_ledgers`' byte for byte.
    """

    held = {str(key) for key in (realm_held or ())}
    own = [str(key) for key in (local_keys or ()) if str(key) not in held]
    merged = merge_archived_ledgers(peer_keys, own, cap=cap)
    own_set = set(own)
    return merged, {key for key in merged if key not in own_set}
